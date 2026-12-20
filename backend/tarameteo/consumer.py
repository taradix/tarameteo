"""MQTT consumer, run by the API as a background task.

There is no separate consumer process: a second one would write every
reading twice and need its own MQTT client id.
"""

import asyncio
import logging

from pydantic import ValidationError
from taraqueue import Queue

from tarameteo.alert_checker import AlertService
from tarameteo.ingest import ingest
from tarameteo.metrics import MQTT_CONNECTED
from tarameteo.mqtt import (
    MQTTConsumer,
    MQTTMessage,
)
from tarameteo.readings import WeatherReading
from tarameteo.ts import TS_ERRORS, TSWriter

logger = logging.getLogger(__name__)

# The app prefix lets other apps share the broker. Sensors flashed before it
# publish on weather/<sensor>/event, and never stop if they don't update.
TOPICS = ("tarameteo/weather/+/event", "weather/+/event")


async def weather_handler(
    message: MQTTMessage,
    ts_writer: TSWriter,
    queue: Queue,
    *,
    alerts: AlertService | None = None,
):
    try:
        # Legacy sensors publish without the app prefix (TOPICS).
        domain, device_id, category = message.topic.removeprefix("tarameteo/").split("/")
    except ValueError:
        logger.warning("Invalid topic format: %s", message.topic)
        return

    if domain != "weather" or category != "event":
        logger.warning("Invalid topic: %s", message.topic)
        return

    try:
        reading = WeatherReading(sensor=device_id, **message.data)
    except (ValidationError, TypeError):
        logger.exception("Invalid weather data format")
        return

    try:
        await ingest([reading], ts_writer, queue, alerts=alerts)
    except TS_ERRORS:
        logger.exception("Error storing weather data for sensor %s", device_id)
        return

    # The firmware leaves rssi out when it has none.
    rssi = "" if reading.rssi is None else f", RSSI={reading.rssi}dBm"
    logger.info(
        "Stored weather data for sensor %s: T=%s°C, H=%s%%, P=%shPa%s",
        device_id, reading.temperature, reading.humidity, reading.pressure, rssi,
    )


async def run(
    ts_writer: TSWriter,
    queue: Queue,
    client_id: str = "weather-consumer",
    topics: tuple[str, ...] = TOPICS,
    *,
    alerts: AlertService | None = None,
) -> None:
    """Run the MQTT consumer as a long-lived coroutine.

    Intended to be launched as an :mod:`asyncio` background task from the
    FastAPI lifespan.  Exits cleanly on :exc:`asyncio.CancelledError`.
    """
    loop = asyncio.get_running_loop()

    async def _async_handler(message: MQTTMessage) -> None:
        await weather_handler(
            message,
            ts_writer=ts_writer,
            queue=queue,
            alerts=alerts,
        )

    def _log_handler_failure(future) -> None:
        if future.cancelled():
            return
        exc = future.exception()
        if exc is not None:
            logger.error("Unhandled error in weather message handler", exc_info=exc)

    def _sync_handler(message: MQTTMessage) -> None:
        future = asyncio.run_coroutine_threadsafe(_async_handler(message), loop)
        future.add_done_callback(_log_handler_failure)

    consumer = MQTTConsumer.from_env(
        client_id=client_id,
        topics=topics,
        on_message=_sync_handler,
    )
    MQTT_CONNECTED.set_function(lambda: consumer.wait_connected(0))
    consumer.connect()
    logger.info("MQTT consumer started.")
    try:
        while consumer.running:
            await asyncio.sleep(1)
    except asyncio.CancelledError:
        logger.info("MQTT consumer stopping.")
    finally:
        consumer.disconnect()
