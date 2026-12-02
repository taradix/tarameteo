"""Prometheus metrics for the background work the health check can't see."""

from prometheus_client import Counter, Gauge

SENSOR_LAST_READING = Gauge(
    "tarameteo_sensor_last_reading_timestamp_seconds",
    "Timestamp of the latest reading stored for each sensor",
    ["sensor"],
)
SOURCE_LAST_SUCCESS = Gauge(
    "tarameteo_source_last_success_timestamp_seconds",
    "When each external source last fetched and stored its readings",
    ["source"],
)
SOURCE_ERRORS = Counter(
    "tarameteo_source_errors",
    "Recoverable errors fetching or storing an external source",
    ["source"],
)
MQTT_CONNECTED = Gauge(
    "tarameteo_mqtt_connected",
    "Whether the MQTT consumer is connected to the broker (1) or not (0)",
)
ALERTS_SENT = Counter(
    "tarameteo_alerts_sent",
    "Alert notifications by channel and result",
    ["channel", "result"],
)
