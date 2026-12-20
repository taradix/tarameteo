"""Integration tests for the nginx service."""

import socket
import ssl

import pytest
from hamcrest import assert_that, contains_string, equal_to, has_entries, has_key, has_properties, is_not
from httpx import AsyncClient
from pytest_xdocker.docker import docker
from pytest_xdocker.retry import retry


@pytest.mark.asyncio
async def test_nginx_redirects_http_to_https(nginx_service):
    async with AsyncClient(base_url=f"http://{nginx_service.ip}") as client:
        response = await client.get("/api/sensors")

    assert_that(response, has_properties(
        status_code=301,
        headers=has_entries(location=f"https://{nginx_service.ip}/api/sensors"),
    ))


@pytest.mark.asyncio
async def test_nginx_proxies_api(nginx_client):
    response = await nginx_client.get("/api/sensors")

    assert_that(response, has_properties(
        status_code=200,
        headers=has_entries({"content-type": "application/json"}),
    ))


@pytest.mark.asyncio
async def test_nginx_proxies_health(nginx_client):
    response = await nginx_client.get("/health")

    assert_that(response, has_properties(
        status_code=200,
        headers=has_entries({"content-type": "application/json"}),
    ))


@pytest.mark.asyncio
async def test_nginx_proxies_frontend(nginx_client):
    response = await nginx_client.get("/")

    assert_that(response, has_properties(
        status_code=200,
        headers=has_entries({"content-type": contains_string("text/html")}),
    ))


@pytest.mark.asyncio
async def test_nginx_sets_hsts_with_preload(nginx_client):
    response = await nginx_client.get("/")

    assert_that(response.headers, has_entries({
        "strict-transport-security": "max-age=31536000; includeSubDomains; preload",
    }))


@pytest.mark.asyncio
async def test_nginx_sets_content_security_policy(nginx_client):
    response = await nginx_client.get("/")

    assert_that(response.headers, has_entries({
        "content-security-policy": contains_string("default-src 'self'"),
    }))


@pytest.mark.asyncio
async def test_nginx_omits_deprecated_xss_protection(nginx_client):
    response = await nginx_client.get("/")

    assert_that(response.headers, is_not(has_key("x-xss-protection")))


def _served_cert(ip):
    context = ssl._create_unverified_context()  # noqa: S323
    with socket.create_connection((ip, 443), timeout=10) as sock, context.wrap_socket(sock) as tls:
        return tls.getpeercert(binary_form=True)


def test_nginx_reloads_on_cert_change(nginx_service, certbot_service):
    """nginx should pick up a rotated certificate without a Docker-socket signal."""
    before = _served_cert(nginx_service.ip)

    # Overwrite the served certificate directly on the shared volume, bypassing
    # the deploy-hook, so only the in-container watcher can trigger the reload.
    rotate = (
        "openssl req -x509 -newkey rsa:2048 -nodes -days 1 "
        "-subj /CN=rotated.test.local "
        "-keyout /etc/letsencrypt/live/privkey.pem "
        "-out /etc/letsencrypt/live/fullchain.pem"
    )
    docker.exec_(certbot_service.name).with_command("sh", "-c", rotate).execute()

    retry(_served_cert, nginx_service.ip).until(is_not(equal_to(before)))
