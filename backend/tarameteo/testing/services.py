"""Service fixtures."""

import os
from functools import partial

import pytest
from httpx import AsyncClient
from pytest_xdocker.compose import ComposeServer, PullPolicy

from tarameteo.ca_client import get_ca_client
from tarameteo.ts import (
    InfluxReader,
    InfluxWriter,
)


@pytest.fixture(scope="session")
def env_vars(compose_project_name):
    """Environment variables for the services.

    Static because they are persisted in volumes, e.g. mysql-vol-1.
    """
    return {
        "COMPOSE_PROJECT_NAME": compose_project_name,
        "BORG_PASSPHRASE": "test",
        "CA_TOKEN": "test",
        "FACTORY_TOKEN": "factory",
        "CERT_SELF_SIGNED": "1",
        "CERT_RELOAD_INTERVAL": "1",
        "INFLUX_PASSWORD": "testtest",  # must be between 8 and 72 characters long
        "INFLUX_TOKEN": "test",
        "MQTT_PASSWORD": "test",
        "SERVER_HOSTNAME": "test.local",
    }


@pytest.fixture(scope="session")
def env_file(env_vars, request):
    """Environment file containing `env_vars`.

    Cached for troubleshooting purposes.
    """
    env_file = request.config.cache.makedir("tarameteo") / "env"
    with env_file.open("w") as f:
        for k, v in env_vars.items():
            f.write(f"{k}={v}\n")

    return env_file


@pytest.fixture(scope="session")
def compose_server(env_file, process, request):
    """Compose server built from source, or for the prebuilt images tagged IMAGE_TAG."""
    image_tag = os.environ.get("IMAGE_TAG")
    return partial(
        ComposeServer,
        env_file=env_file,
        compose_files=[request.config.rootpath.parent / "compose.yml"],
        build=not image_tag,
        pull=PullPolicy.MISSING if image_tag else None,
        process=process,
    )


@pytest.fixture(scope="session")
def api_service(compose_server):
    """API service fixture."""
    server = compose_server("Application startup complete")
    with server.run("api") as service:
        yield service


@pytest.fixture
async def api_client(api_service):
    """Client to the API service fixture."""
    url = f"http://{api_service.ip}"
    async with AsyncClient(base_url=url, timeout=5.0) as client:
        yield client


@pytest.fixture(scope="session")
def borgmatic_service(compose_server, api_service):
    """Borgmatic service fixture, backing up to the borgmatic-repository volume."""
    server = compose_server("crond: crond")
    with server.run("borgmatic") as service:
        yield service


@pytest.fixture(scope="session")
def ca_service(compose_server):
    """CA service fixture."""
    server = compose_server("Application startup complete")
    with server.run("ca") as service:
        yield service


@pytest.fixture
def ca_client(ca_service):
    """Client to the CA service fixture."""
    env = {
        "CA_URL": f"http://{ca_service.ip}/v1/certs",
        **ca_service.env,
    }
    yield from get_ca_client(env)


@pytest.fixture(scope="session")
def influxdb_service(compose_server):
    """InfluxDB service fixture."""
    server = compose_server("port=8086")
    with server.run("influxdb") as service:
        yield service


@pytest.fixture(scope="session")
def influxdb_reader(influxdb_service):
    env = influxdb_service.env
    return InfluxReader.from_url(
        url=f"http://{influxdb_service.ip}:8086",
        token=env["DOCKER_INFLUXDB_INIT_ADMIN_TOKEN"],
        org=env["DOCKER_INFLUXDB_INIT_ORG"],
        bucket=env["DOCKER_INFLUXDB_INIT_BUCKET"],
    )


@pytest.fixture(scope="session")
def influxdb_writer(influxdb_service):
    env = influxdb_service.env
    return InfluxWriter.from_url(
        url=f"http://{influxdb_service.ip}:8086",
        token=env["DOCKER_INFLUXDB_INIT_ADMIN_TOKEN"],
        org=env["DOCKER_INFLUXDB_INIT_ORG"],
        bucket=env["DOCKER_INFLUXDB_INIT_BUCKET"],
    )


@pytest.fixture(scope="session")
def mosquitto_service(compose_server):
    """Mosquitto service fixture."""
    server = compose_server("mosquitto version 2.0.* running")
    with server.run("mosquitto") as service:
        yield service


@pytest.fixture(scope="session")
def certbot_service(compose_server):
    """Certbot service fixture, with a self-signed dev cert."""
    server = compose_server("Ready")
    with server.run("certbot") as service:
        yield service


@pytest.fixture(scope="session")
def nginx_service(compose_server):
    """Nginx service fixture."""
    server = compose_server("start worker process")
    with server.run("nginx") as service:
        yield service


@pytest.fixture
async def nginx_client(nginx_service):
    """Client to the nginx service fixture, over the self-signed dev cert."""
    url = f"https://{nginx_service.ip}"
    async with AsyncClient(base_url=url, timeout=5.0, verify=False) as client:  # noqa: S501
        yield client
