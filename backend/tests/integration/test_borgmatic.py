"""Integration tests for the borgmatic service."""

from subprocess import PIPE, STDOUT

import pytest
from pytest_xdocker.docker import docker


def borgmatic(service, *args):
    """Run borgmatic in the service."""
    return docker.exec_(service.name).with_command("borgmatic", *args).execute()


def sqlite(service, sql):
    """Run SQL on alerts.db from the service."""
    return docker.exec_(service.name).with_command("sqlite3", "/backup/alert-data/alerts.db", sql).execute()


def test_borgmatic_restore_alerts_database(borgmatic_service):
    """Restoring the latest archive should bring back a deleted row."""
    value = sqlite(
        borgmatic_service,
        "DROP TABLE IF EXISTS borgmatic_test;"
        " CREATE TABLE borgmatic_test AS SELECT hex(randomblob(8)) AS value;"
        " SELECT value FROM borgmatic_test",
    ).strip()
    borgmatic(borgmatic_service, "create")
    sqlite(borgmatic_service, "DELETE FROM borgmatic_test")

    borgmatic(borgmatic_service, "restore", "--archive", "latest")

    assert sqlite(borgmatic_service, "SELECT value FROM borgmatic_test").strip() == value


@pytest.fixture(scope="module")
def archived_paths(borgmatic_service):
    """Paths in a new archive."""
    borgmatic(borgmatic_service, "create")
    return borgmatic(borgmatic_service, "list", "--archive", "latest", "--format", "{path}{NL}").splitlines()


@pytest.mark.parametrize(
    "path",
    [
        "backup/ca-issued",
        "backup/ca-tls/ca.key",
        "backup/ca-tls/ca.pem",
        "backup/influxdb",
    ],
)
def test_borgmatic_archives_source(archived_paths, path):
    """The latest archive should contain each source."""
    assert path in archived_paths


def test_borgmatic_archives_influxdb_manifest(archived_paths):
    """The latest archive should contain influx backup's manifest, which influx restore needs."""
    assert any(p.startswith("backup/influxdb/") and p.endswith(".manifest") for p in archived_paths)


def test_borgmatic_dumps_alerts_database_only(archived_paths):
    """The live alerts.db should be left out, for its consistent dump."""
    assert "backup/alert-data/alerts.db" not in archived_paths


def test_borgmatic_finds_latest_archive_from_a_new_container(archived_paths, compose_server):
    """A new container, like after a deploy, should find the archives of the previous one."""
    result = (
        compose_server("crond: crond")
        .compose(docker)
        .run("borgmatic")
        .with_remove()
        .with_command("borgmatic", "list", "--archive", "latest", "--format", "{path}{NL}")
        .execute(stdout=PIPE, stderr=STDOUT, text=True)
    )

    assert "backup/ca-tls/ca.key" in result.stdout.splitlines()
