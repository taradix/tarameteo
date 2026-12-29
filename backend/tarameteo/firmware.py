"""Firmware images the stations update to, with one manifest per board."""

import hashlib
import os
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Self

import paho.mqtt.publish
from attrs import define
from pydantic import BaseModel, Field

from tarameteo.fs import atomic_write

if TYPE_CHECKING:
    from paho.mqtt.publish import AuthParameter

# The size of an app slot in firmware/partitions.csv.
MAX_SIZE = 0x1E0000
# First byte of an ESP image header (esp_image_header_t.magic).
ESP_IMAGE_MAGIC = 0xE9
# Board and version name path segments, so no dots first (no "..").
NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$"
# The longest manifest a board takes, FirmwareManifest::MAX_MESSAGE_BYTES in firmware/lib/OtaUpdater.
MAX_MANIFEST_BYTES = 896
# The RSA-3072 PSS signatures the boards verify, in bytes.
SIGNATURE_BYTES = 384


class FirmwareManifest(BaseModel):
    """The latest image of a board, which the boards parse (firmware/lib/OtaUpdater)."""

    version: str = Field(..., description="Release version, from the firmware-v<version> tag")
    sha256: str = Field(..., description="SHA-256 of the image, in lowercase hex")
    size: int = Field(..., description="Size of the image in bytes")
    url: str = Field(..., description="Where the boards download the image")
    signature: str = Field(
        ..., description="Base64 RSA-PSS signature by the release key of '<board> <version> <size> <sha256>'",
    )


@define
class FirmwareStore:
    """The images under root/<board>/<version>.bin, each board's latest in root/<board>/manifest.json."""

    root: Path
    base_url: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Self:
        return cls(Path(env["FIRMWARE_DIR"]), env["FIRMWARE_BASE_URL"].rstrip("/"))

    def manifest(self, board: str) -> FirmwareManifest | None:
        try:
            return FirmwareManifest.model_validate_json((self.root / board / "manifest.json").read_text())
        except FileNotFoundError:
            return None

    def image(self, board: str, version: str) -> Path | None:
        path = self.root / board / f"{version}.bin"
        return path if path.is_file() else None

    def add(self, board: str, version: str, data: bytes, signature: str) -> FirmwareManifest:
        """Store the image and make it the board's latest. Return its manifest.

        Raise ValueError, storing nothing, for a manifest longer than the boards take.
        """
        manifest = FirmwareManifest(
            version=version,
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
            url=f"{self.base_url}/api/firmware/{board}/{version}.bin",
            signature=signature,
        )
        if len(manifest.model_dump_json()) > MAX_MANIFEST_BYTES:
            raise ValueError(f"Manifest is longer than the {MAX_MANIFEST_BYTES} bytes boards take")
        directory = self.root / board
        atomic_write([
            (directory / f"{version}.bin", data, 0o644),
            (directory / "manifest.json", manifest.model_dump_json().encode(), 0o644),
        ])
        return manifest


def publish_manifest(
    board: str, manifest: FirmwareManifest, env: Mapping[str, str] = os.environ, *, check_hostname: bool = True,
) -> None:
    """Publish the manifest retained on tarameteo/firmware/<board>, which the boards read each time they wake.

    Also on firmware/<board>, where boards flashed before the app prefix read it, so they can update.
    """
    auth: AuthParameter = {"username": env["MQTT_USERNAME"]}
    if (password := env.get("MQTT_PASSWORD")) is not None:
        auth["password"] = password
    payload = manifest.model_dump_json()
    paho.mqtt.publish.multiple(
        [{"topic": topic, "payload": payload, "qos": 1, "retain": True}
         for topic in (f"tarameteo/firmware/{board}", f"firmware/{board}")],
        hostname=env.get("MQTT_BROKER_HOST", "mqtt"),
        port=int(env.get("MQTT_BROKER_PORT", "8883")),
        auth=auth,
        tls={"ca_certs": env["MQTT_CA_PATH"], "insecure": not check_hostname},
    )
