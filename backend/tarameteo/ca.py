"""Certificate Authority (CA) service."""

import json
import os
import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from attrs import define, field
from cryptography import x509
from cryptography.x509.oid import NameOID
from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
)

from tarameteo.auth import bearer_token
from tarameteo.ca_client import (
    IssueCertificateRequest,
    IssueCertificateResponse,
)
from tarameteo.crypto import load_csr
from tarameteo.pki import CertificateMaterial, sign_csr_pem

app = FastAPI(
    title="TaraMeteo Certificate Authority",
)

SENSOR_ID = re.compile(r"tm-[0-9a-f]{6}")


class AlreadyIssuedError(Exception):
    """Raised when a sensor ID already has a certificate and the request doesn't replace it."""


def sensor_id_of(csr_pem: str) -> str:
    """Sensor ID that a client CSR names as its only CN.

    :raises ValueError: when the CSR doesn't name exactly one sensor ID, or has a SAN.
    """
    csr = load_csr(csr_pem)
    names = [a.value for a in csr.subject.get_attributes_for_oid(NameOID.COMMON_NAME)]
    if len(names) != 1 or not isinstance(names[0], str) or not SENSOR_ID.fullmatch(names[0]):
        raise ValueError("A client certificate needs exactly one CN like tm-1a2b3c")
    try:
        csr.extensions.get_extension_for_class(x509.SubjectAlternativeName)
    except x509.ExtensionNotFound:
        return names[0]
    raise ValueError("A client certificate can't have a SAN")


@define
class CertificateAuthority:
    """Signs CSRs with the CA key, and logs the sensor certificates it issues."""

    key_path: Path
    cert_path: Path
    issued_path: Path
    _lock: threading.Lock = field(factory=threading.Lock, init=False)

    @classmethod
    def from_env(cls) -> CertificateAuthority:
        return cls(
            Path(os.getenv("CA_KEY", "/tls/ca.key")),
            Path(os.getenv("CA_CERT", "/tls/ca.pem")),
            Path(os.getenv("CA_ISSUED", "/issued/issued.jsonl")),
        )

    def issued_sensor_ids(self) -> set[str]:
        if not self.issued_path.exists():
            return set()
        lines = self.issued_path.read_text().splitlines()
        return {json.loads(line)["sensor_id"] for line in lines if line}

    def issue(self, request: IssueCertificateRequest) -> CertificateMaterial:
        """Sign the CSR in `request`; a client CSR must name a sensor ID.

        :raises ValueError: when the CSR is invalid, or a client CSR doesn't name a sensor ID.
        :raises AlreadyIssuedError: when the sensor ID has a certificate and the request doesn't replace it.
        """
        # Server certificates aren't logged: mosquitto-init asks for one on every deploy.
        sensor_id = None if request.server_auth else sensor_id_of(request.csr_pem)
        with self._lock:
            if sensor_id and not request.replace and sensor_id in self.issued_sensor_ids():
                raise AlreadyIssuedError(f"{sensor_id} already has a certificate; replace it to issue another")

            material = sign_csr_pem(
                csr_pem=request.csr_pem,
                ca_cert_pem=self.cert_path.read_text(),
                ca_key_pem=self.key_path.read_text(),
                client_auth=request.client_auth,
                server_auth=request.server_auth,
                ttl_days=request.ttl_days,
                no_expiry=request.no_expiry,
            )
            if sensor_id:
                entry = {
                    "sensor_id": sensor_id,
                    "serial_number": material.serial_number,
                    "not_after": material.not_after.isoformat(),
                    "issued_at": datetime.now(UTC).isoformat(),
                }
                with self.issued_path.open("a") as f:
                    f.write(json.dumps(entry) + "\n")

        return material


authority = CertificateAuthority.from_env()


def get_authority() -> CertificateAuthority:
    return authority


@app.post("/v1/certs", response_model=IssueCertificateResponse, dependencies=[Depends(bearer_token("CA_TOKEN"))])
def issue_cert(
    request: IssueCertificateRequest,
    authority: Annotated[CertificateAuthority, Depends(get_authority)],
) -> IssueCertificateResponse:
    try:
        return authority.issue(request)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except AlreadyIssuedError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@app.get("/health", include_in_schema=False)
def get_health() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok"}
