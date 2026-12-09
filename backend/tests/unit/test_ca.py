"""Unit tests for the ca module."""

import json

import pytest
from hamcrest import (
    assert_that,
    contains_exactly,
    contains_string,
    equal_to,
    has_entries,
    has_properties,
    not_,
)

from tarameteo.ca import (
    AlreadyIssuedError,
    CertificateAuthority,
    get_authority,
)
from tarameteo.ca import app as ca
from tarameteo.ca_client import IssueCertificateRequest
from tarameteo.crypto import generate_key_pem
from tarameteo.pki import create_csr_pem, self_sign_ca_key_pem


@pytest.fixture
def authority(tmp_path, unique):
    """Certificate authority with a fresh CA and an empty issuance log."""
    ca_key_pem = generate_key_pem()
    ca_cert_pem = self_sign_ca_key_pem(ca_key_pem, subject=unique("subject")).cert_pem
    (tmp_path / "ca.key").write_text(ca_key_pem)
    (tmp_path / "ca.pem").write_text(ca_cert_pem)
    return CertificateAuthority(tmp_path / "ca.key", tmp_path / "ca.pem", tmp_path / "issued.jsonl")


def client_request(common_name, **kwargs):
    """Request for a client certificate with `common_name`."""
    return IssueCertificateRequest(csr_pem=create_csr_pem(generate_key_pem(), common_name), **kwargs)


def server_request():
    """Request for a server certificate, like mosquitto-init makes on every deploy."""
    csr_pem = create_csr_pem(generate_key_pem(), "mosquitto", san_dns=["tarameteo-mosquitto"])
    return IssueCertificateRequest(csr_pem=csr_pem, client_auth=False, server_auth=True)


def test_issue_sensor_certificate(authority, unique):
    """A client certificate should be issued for a sensor ID."""
    sensor_id = unique("sensor_id")

    material = authority.issue(client_request(sensor_id))

    assert_that(material.subject, contains_string(f"CN={sensor_id}"))


@pytest.mark.parametrize("common_name", ["station-01", "tm-1A2B3C", "tm-1a2b3c4", "tm-1a2b3"])
def test_issue_rejects_other_names(authority, common_name):
    """A client certificate should only be issued for a CN like tm-1a2b3c."""
    with pytest.raises(ValueError, match="CN like tm-"):
        authority.issue(client_request(common_name))


def test_issue_rejects_client_san(authority, unique):
    """A client certificate should not be issued with a SAN."""
    csr_pem = create_csr_pem(generate_key_pem(), unique("sensor_id"), san_dns=["example.com"])

    with pytest.raises(ValueError, match="SAN"):
        authority.issue(IssueCertificateRequest(csr_pem=csr_pem))


def test_issue_refuses_second_certificate(authority, unique):
    """A sensor ID that already has a certificate should not get another one."""
    sensor_id = unique("sensor_id")
    authority.issue(client_request(sensor_id))

    with pytest.raises(AlreadyIssuedError):
        authority.issue(client_request(sensor_id))


def test_issue_replaces_certificate(authority, unique):
    """A sensor ID should get another certificate when the request replaces it."""
    sensor_id = unique("sensor_id")
    first = authority.issue(client_request(sensor_id))

    second = authority.issue(client_request(sensor_id, replace=True))

    assert_that(second.serial_number, not_(equal_to(first.serial_number)))


def test_issue_server_certificate_again(authority):
    """A server certificate should be issued again, since mosquitto-init asks on every deploy."""
    authority.issue(server_request())

    material = authority.issue(server_request())

    assert_that(material.subject, contains_string("CN=mosquitto"))


def test_issue_logs_sensor_certificate(authority, unique):
    """An issued client certificate should be logged with its sensor ID and serial number."""
    sensor_id = unique("sensor_id")

    material = authority.issue(client_request(sensor_id))

    lines = authority.issued_path.read_text().splitlines()
    assert_that([json.loads(line) for line in lines], contains_exactly(has_entries(
        sensor_id=sensor_id,
        serial_number=material.serial_number,
    )))


@pytest.fixture
def ca_with_authority(ca_app, authority, monkeypatch, unique):
    """CA app issuing with `authority`, and its bearer token header."""
    token = unique("text")
    monkeypatch.setenv("CA_TOKEN", token)
    ca.dependency_overrides[get_authority] = lambda: authority
    try:
        yield ca_app, {"Authorization": f"Bearer {token}"}
    finally:
        ca.dependency_overrides.pop(get_authority, None)


def test_certs_post_other_name(ca_with_authority):
    """Posting a client CSR whose CN isn't a sensor ID should be a bad request."""
    client, headers = ca_with_authority

    response = client.post("/v1/certs", json=client_request("station-01").model_dump(), headers=headers)

    assert_that(response, has_properties(status_code=400))


def test_certs_post_already_issued(ca_with_authority, unique):
    """Posting a CSR for a sensor ID that already has a certificate should be a conflict."""
    client, headers = ca_with_authority
    sensor_id = unique("sensor_id")
    client.post("/v1/certs", json=client_request(sensor_id).model_dump(), headers=headers)

    response = client.post("/v1/certs", json=client_request(sensor_id).model_dump(), headers=headers)

    assert_that(response, has_properties(status_code=409))


def test_healthz_get(ca_app):
    """Getting the /healthz should return an "ok" status."""
    result = ca_app.get("/healthz")

    assert_that(result.json(), has_entries(status="ok"))
