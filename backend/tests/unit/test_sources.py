"""Unit tests for source runner error policy."""

from dataclasses import dataclass
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import httpx
import pytest
from hamcrest import assert_that, contains_exactly, equal_to, greater_than_or_equal_to, has_properties
from influxdb_client.rest import ApiException
from prometheus_client import REGISTRY

from tarameteo.readings import AggregateReading
from tarameteo.source import Source
from tarameteo.sources import (
    _run_source_backfill,
    _run_source_once,
)


@dataclass
class _Sensor:
    device_id: str = "sensor-1"


class _RecoverableSource(Source):
    @property
    def _sensors(self) -> list[_Sensor]:
        return [_Sensor()]

    async def run_once(self, client):
        raise httpx.ConnectError("down")


class _UnexpectedSource(Source):
    @property
    def _sensors(self) -> list[_Sensor]:
        return [_Sensor()]

    async def run_once(self, client):
        raise RuntimeError("boom")

    async def backfill_run(self, client, ts_writer, from_year, from_month, to_year, to_month) -> None:
        raise RuntimeError("boom")


async def test_run_source_once_swallows_recoverable(memory_writer, memory_queue):
    source = _RecoverableSource()
    async with httpx.AsyncClient(timeout=1) as client:
        await _run_source_once(source, client, memory_writer, memory_queue)


async def test_run_source_once_counts_recoverable_errors(memory_writer, memory_queue):
    labels = {"source": "_RecoverableSource"}
    before = REGISTRY.get_sample_value("tarameteo_source_errors_total", labels) or 0
    async with httpx.AsyncClient(timeout=1) as client:
        await _run_source_once(_RecoverableSource(), client, memory_writer, memory_queue)
    assert_that(REGISTRY.get_sample_value("tarameteo_source_errors_total", labels), equal_to(before + 1))


async def test_run_source_once_sets_last_success(memory_writer, memory_queue):
    start = datetime.now(UTC).timestamp()
    async with httpx.AsyncClient(timeout=1) as client:
        await _run_source_once(_AggregateSource(), client, memory_writer, memory_queue)
    last = REGISTRY.get_sample_value("tarameteo_source_last_success_timestamp_seconds", {"source": "_AggregateSource"})
    assert_that(last, greater_than_or_equal_to(start))


async def test_run_source_once_swallows_store_errors(memory_queue):
    """An Influx failure should be logged, not end the sync loop."""
    class BrokenWriter:
        def write_points(self, points):
            raise ApiException(status=503)

    async with httpx.AsyncClient(timeout=1) as client:
        await _run_source_once(_AggregateSource(), client, BrokenWriter(), memory_queue)


async def test_run_source_once_raises_unexpected(memory_writer, memory_queue):
    source = _UnexpectedSource()
    async with httpx.AsyncClient(timeout=1) as client:
        with pytest.raises(RuntimeError, match="boom"):
            await _run_source_once(source, client, memory_writer, memory_queue)


class _AggregateSource(Source):
    async def run_once(self, client):
        return [AggregateReading(sensor="station", timestamp=datetime.now(UTC), rain=12.0)]


async def test_run_source_once_publishes_and_checks_alerts(memory_writer, memory_queue):
    alerts = AsyncMock()
    alerts.check_reading.side_effect = [OSError("db down"), None]
    async with memory_queue.connect("weather:station") as q, httpx.AsyncClient(timeout=1) as client:
        # A failing check is logged, not raised, so the sync loop keeps going.
        for _ in range(2):
            await _run_source_once(_AggregateSource(), client, memory_writer, q, alerts=alerts)
        assert_that(AggregateReading.model_validate_json(await q.receive(1)).rain, equal_to(12.0))
    assert_that(alerts.check_reading.call_count, equal_to(2))


class _TwoDaySource(Source):
    async def run_once(self, client):
        return [
            AggregateReading(
                sensor="station", timestamp=datetime(2026, 1, d, tzinfo=UTC), latitude=45.5, longitude=-73.6, rain=d,
            )
            for d in (1, 2)
        ]


async def test_run_source_once_stores_all_and_publishes_latest(memory_store, memory_writer, memory_queue):
    async with memory_queue.connect("weather:station") as q, httpx.AsyncClient(timeout=1) as client:
        await _run_source_once(_TwoDaySource(), client, memory_writer, q)
        assert_that(AggregateReading.model_validate_json(await q.receive(1)).rain, equal_to(2.0))
    assert_that(memory_store.points, contains_exactly(
        has_properties(measurement="weather_aggregate", tags=equal_to({"device_id": "station", "latitude": "45.5000", "longitude": "-73.6000"}),
            fields={"rain": 1.0}),
        has_properties(fields={"rain": 2.0}),
    ))


async def test_run_source_backfill_raises_unexpected(memory_writer):
    source = _UnexpectedSource()
    async with httpx.AsyncClient(timeout=1) as client:
        with pytest.raises(RuntimeError, match="boom"):
            await _run_source_backfill(source, client, memory_writer, 2025, 1, 2025, 1)
