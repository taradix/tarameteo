"""API service."""

import asyncio
import binascii
import logging
import os
import uuid
from base64 import b64decode
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Path,
    Query,
    Request,
)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from prometheus_fastapi_instrumentator import Instrumentator
from taraqueue import Queue, QueueEmpty

from tarameteo import alert_text
from tarameteo.alert_checker import CONFIRM_EXPIRY, AlertAction, AlertService, run_offline_checks
from tarameteo.alerts import Alert, AlertCreate, AlertRule, AlertStore, ManageRequest, PushAlert, PushTokenUpdate
from tarameteo.auth import bearer_token
from tarameteo.ca_client import (
    CAClient,
    IssueCertificateError,
    IssueCertificateRequest,
    IssueCertificateResponse,
    get_ca_client,
)
from tarameteo.consumer import run as run_consumer
from tarameteo.db import SessionLocal
from tarameteo.firmware import (
    ESP_IMAGE_MAGIC,
    MAX_SIZE,
    NAME_PATTERN,
    SIGNATURE_BYTES,
    FirmwareManifest,
    FirmwareStore,
    publish_manifest,
)
from tarameteo.notifier import FcmNotifier, SmtpNotifier
from tarameteo.readings import AggregateReading, WeatherReading
from tarameteo.sensors import (
    BBox,
    ClusterList,
    SensorInfo,
    SensorList,
    SensorService,
)
from tarameteo.sources import run_sync
from tarameteo.ts import (
    InfluxReader,
    InfluxWriter,
    TSReader,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start background tasks (MQTT consumer and external sources) on startup."""
    tasks = []
    app.state.queue = Queue.from_url("memory://")
    app.state.ts_reader = None
    app.state.ts_writer = None

    notifier = SmtpNotifier.from_env() if os.environ.get("SMTP_HOST") else None
    push = FcmNotifier.from_env() if os.environ.get("FCM_CREDENTIALS") else None
    # Alerts need a secret to sign links, and at least one way to send them.
    alerts = None
    if os.environ.get("ALERT_SECRET") and (notifier or push):
        alerts = AlertService.from_env(notifier, push)
    app.state.alerts = alerts
    app.state.manage_sent = {}

    if os.environ.get("INFLUX_URL"):
        app.state.ts_reader = InfluxReader.from_env()
        app.state.ts_writer = InfluxWriter.from_env()

        tasks.append(
            asyncio.create_task(run_sync(app.state.ts_writer, app.state.queue, alerts=alerts), name="sources-sync"),
        )

        tasks.append(
            asyncio.create_task(run_consumer(app.state.ts_writer, app.state.queue, alerts=alerts), name="mqtt-consumer"),
        )

        if alerts:
            tasks.append(asyncio.create_task(run_offline_checks(alerts, app.state.ts_reader), name="offline-checks"))

    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        if push:
            await push.client.aclose()


app = FastAPI(
    title="TaraMeteo API",
    docs_url="/api/swagger",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
# No CORS: the web app reaches /api on its own origin, through nginx or the Vite dev proxy.


def get_ts_reader(request: Request) -> TSReader:
    return request.app.state.ts_reader


TSReaderDep = Annotated[TSReader, Depends(get_ts_reader)]


def get_sensor_service(ts_reader: TSReaderDep) -> SensorService:
    return SensorService(ts_reader=ts_reader)


SensorServiceDep = Annotated[SensorService, Depends(get_sensor_service)]


def get_queue(request: Request) -> Queue:
    return request.app.state.queue


QueueDep = Annotated[Queue, Depends(get_queue)]


@app.post("/api/certs", response_model=IssueCertificateResponse, dependencies=[Depends(bearer_token("FACTORY_TOKEN"))])
def post_cert(
    request: IssueCertificateRequest,
    ca_client: Annotated[CAClient, Depends(get_ca_client)],
) -> IssueCertificateResponse:
    # Server certificates are issued on the internal network only (mosquitto-init calls the CA directly).
    if request.server_auth:
        raise HTTPException(status_code=403, detail="Server certificates are not issued through the public API")
    try:
        return ca_client.issue_certificate(request)
    except IssueCertificateError as e:
        if e.status_code in (400, 409):
            raise HTTPException(status_code=e.status_code, detail=e.reason) from e
        raise


BBOX_DESCRIPTION = "Map area as west,south,east,north in degrees; west > east crosses the antimeridian"


def _parse_bbox(value: str) -> BBox:
    try:
        bbox = BBox(*(float(v) for v in value.split(",")))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="bbox must be west,south,east,north") from None
    if not (
        -180 <= bbox.west <= 180 and -180 <= bbox.east <= 180 and -90 <= bbox.south <= bbox.north <= 90
    ):
        raise HTTPException(status_code=422, detail="bbox is out of range, or south is above north")
    return bbox


@app.get("/api/sensors")
def get_sensors(
    service: SensorServiceDep,
    names: Annotated[list[str] | None, Query(max_length=100, description="Only sensors with these exact names")] = None,
    q: Annotated[str | None, Query(min_length=1, max_length=100, description="Only names containing this, any case")] = None,
    bbox: Annotated[str | None, Query(description=BBOX_DESCRIPTION)] = None,
    latitude: Annotated[float | None, Query(ge=-90, le=90, description="Sort nearest first from this point")] = None,
    longitude: Annotated[float | None, Query(ge=-180, le=180, description="Sort nearest first from this point")] = None,
    radius: Annotated[float | None, Query(gt=0, description="Only sensors within this many km of the point")] = None,
    limit: Annotated[int | None, Query(ge=1, le=200, description="At most this many sensors; see truncated")] = None,
) -> SensorList:
    near = (latitude, longitude) if latitude is not None and longitude is not None else None
    if near is None and (latitude, longitude, radius) != (None, None, None):
        raise HTTPException(status_code=422, detail="latitude and longitude go together, and radius needs both")
    return service.list_sensors(
        names=names,
        q=q,
        bbox=_parse_bbox(bbox) if bbox is not None else None,
        near=near,
        radius_km=radius,
        limit=limit,
    )


@app.get("/api/sensors/clusters")
def get_sensor_clusters(
    service: SensorServiceDep,
    bbox: Annotated[str, Query(description=BBOX_DESCRIPTION)],
    zoom: Annotated[int, Query(ge=0, le=22, description="Map zoom level, which sets the cluster size")],
) -> ClusterList:
    return service.cluster_sensors(_parse_bbox(bbox), zoom)


@app.get("/api/sensors/{name}")
def get_sensor(name: str, service: SensorServiceDep) -> SensorInfo:
    try:
        return service.get_sensor(name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/sensors/{name}/weather")
def get_sensor_weather(
    name: str,
    service: SensorServiceDep,
    start: Annotated[datetime, Query(description="ISO timestamp (inclusive)")],
    end: Annotated[datetime | None, Query(description="ISO timestamp (exclusive)")] = None,
    limit: Annotated[int | None, Query(ge=1, le=10000)] = None,
) -> list[WeatherReading]:
    return service.get_weather(name, start=start, end=end, limit=limit)


@app.get("/api/sensors/{name}/weather/aggregate")
def get_sensor_weather_aggregate(
    name: str,
    service: SensorServiceDep,
    start: Annotated[datetime, Query(description="ISO timestamp (inclusive)")],
    end: Annotated[datetime | None, Query(description="ISO timestamp (exclusive)")] = None,
    limit: Annotated[int | None, Query(ge=1, le=10000)] = None,
) -> list[AggregateReading]:
    return service.get_weather_aggregate(name, start=start, end=end, limit=limit)


@app.get("/api/sensors/{name}/weather/stream")
async def stream_sensor_weather(name: str, request: Request, queue: QueueDep) -> StreamingResponse:
    async def event_generator():
        async with queue.connect(f"weather:{name}") as q:
            while not await request.is_disconnected():
                try:
                    message = await q.receive(timeout=60)
                    yield f"data: {message}\n\n"
                except QueueEmpty:
                    yield ": ping\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- Alert endpoints ---


def get_alert_store() -> Iterator[AlertStore]:
    db = SessionLocal()
    try:
        yield AlertStore(db)
    finally:
        db.close()


AlertStoreDep = Annotated[AlertStore, Depends(get_alert_store)]


def get_alert_service(request: Request) -> AlertService:
    if request.app.state.alerts is None:
        raise HTTPException(status_code=503, detail="Alert service not configured")
    return request.app.state.alerts


AlertServiceDep = Annotated[AlertService, Depends(get_alert_service)]


def get_email_service(alerts: AlertServiceDep) -> AlertService:
    if alerts.notifier is None:
        raise HTTPException(status_code=503, detail="Email alerts not configured")
    return alerts


def get_push_service(alerts: AlertServiceDep) -> AlertService:
    if alerts.push is None:
        raise HTTPException(status_code=503, detail="Push alerts not configured")
    return alerts


EmailServiceDep = Annotated[AlertService, Depends(get_email_service)]
PushServiceDep = Annotated[AlertService, Depends(get_push_service)]
# The FCM token both names the install and authorizes it, so it travels in a header, never in a URL.
PushTokenDep = Annotated[str, Header(alias="X-Push-Token", max_length=512)]

MAX_ALERTS = 20
# Confirm emails an address can be sent per day, so the form can't flood a stranger's inbox.
# NOTE: no per-IP limit; add one (at the proxy) if someone sprays many addresses.
MAX_PENDING = 3


@app.post("/api/alerts", status_code=201)
async def post_alert(
    body: AlertCreate, alerts: EmailServiceDep, alert_store: AlertStoreDep, service: SensorServiceDep,
) -> dict[str, str]:
    # The sensor name goes into an email to an unconfirmed address, so only send names we know.
    sensors = (await asyncio.to_thread(service.list_sensors, names=[body.sensor])).sensors
    if not sensors:
        raise HTTPException(status_code=422, detail=f"Unknown sensor {body.sensor!r}")

    await asyncio.to_thread(alert_store.delete_unconfirmed, datetime.now(UTC) - CONFIRM_EXPIRY)
    if await asyncio.to_thread(alert_store.count_by_email, body.email) >= MAX_ALERTS:
        raise HTTPException(status_code=409, detail=f"At most {MAX_ALERTS} alerts per email")
    # Same answer as when sent, so this doesn't tell anyone about the address.
    if await asyncio.to_thread(alert_store.count_by_email, body.email, confirmed=False) >= MAX_PENDING:
        return {"status": "confirmation_sent"}

    alert = Alert(id=uuid.uuid4().hex, **body.model_dump())
    # Saved only once sent, so a failed send doesn't leave a pending alert that counts against MAX_PENDING.
    await alerts.send_confirm(alert, sensors[0].label)
    await asyncio.to_thread(alert_store.create, alert)
    return {"status": "confirmation_sent"}


INVALID_PAGE = alert_text.page("fr", alert_text.INVALID)
GONE_PAGE = alert_text.page("fr", alert_text.GONE)


def _token_alert(token: str, action: AlertAction, alerts: AlertService, alert_store: AlertStore) -> Alert | HTMLResponse:
    """The alert an email link points to, or the error page to show instead."""
    payload = alerts.verify(token, action)
    if payload is None:
        return HTMLResponse(INVALID_PAGE, 400)
    return alert_store.get(payload["alert_id"]) or HTMLResponse(GONE_PAGE, 404)


def _alert_page(alert: Alert, service: SensorService, title: str, button: str | None = None) -> HTMLResponse:
    """A page about the alert: the title from its language's text, with its rule filled in."""
    text, rule = alert_text.TEXT[alert.language], alert_text.rule(alert, label=service.get_label(alert.sensor))
    if button is None:
        return HTMLResponse(alert_text.page(alert.language, text[title].format(rule=rule)))
    return HTMLResponse(alert_text.page(alert.language, text[title], rule, button=text[button]))


# Email links only show a button; acting on GET would let link scanners confirm or stop alerts.


@app.get("/api/alerts/confirm/{token}", response_class=HTMLResponse)
def confirm_alert_page(
    token: str, alerts: AlertServiceDep, alert_store: AlertStoreDep, service: SensorServiceDep,
) -> HTMLResponse:
    alert = _token_alert(token, AlertAction.confirm, alerts, alert_store)
    if isinstance(alert, HTMLResponse):
        return alert
    if alert.confirmed:
        return _alert_page(alert, service, "confirmed")
    return _alert_page(alert, service, "confirm_title", "confirm_button")


@app.post("/api/alerts/confirm/{token}", response_class=HTMLResponse)
def confirm_alert(
    token: str, alerts: AlertServiceDep, alert_store: AlertStoreDep, service: SensorServiceDep,
) -> HTMLResponse:
    alert = _token_alert(token, AlertAction.confirm, alerts, alert_store)
    if isinstance(alert, HTMLResponse):
        return alert
    alert_store.confirm(alert.id)
    return _alert_page(alert, service, "confirmed")


@app.get("/api/alerts/unsubscribe/{token}", response_class=HTMLResponse)
def unsubscribe_alert_page(
    token: str, alerts: AlertServiceDep, alert_store: AlertStoreDep, service: SensorServiceDep,
) -> HTMLResponse:
    alert = _token_alert(token, AlertAction.unsubscribe, alerts, alert_store)
    if isinstance(alert, HTMLResponse):
        return alert
    return _alert_page(alert, service, "remove_title", "remove_button")


# Also the one-click unsubscribe target for the List-Unsubscribe-Post header.
@app.post("/api/alerts/unsubscribe/{token}", response_class=HTMLResponse)
def unsubscribe_alert(token: str, alerts: AlertServiceDep, alert_store: AlertStoreDep) -> HTMLResponse:
    alert = _token_alert(token, AlertAction.unsubscribe, alerts, alert_store)
    if isinstance(alert, HTMLResponse):
        return alert
    alert_store.delete(alert.id)
    return HTMLResponse(alert_text.page(alert.language, alert_text.TEXT[alert.language]["removed"]))


# One manage email per address this often, so the form can't flood an inbox.
MANAGE_EVERY = timedelta(minutes=5)


@app.post("/api/alerts/manage", status_code=202)
async def post_alert_manage(
    body: ManageRequest, request: Request, alerts: EmailServiceDep, alert_store: AlertStoreDep,
) -> dict[str, str]:
    """Email a link to see and stop the address's alerts; the answer is the same whether or not it has any."""
    email, now = body.email.lower(), datetime.now(UTC)
    # NOTE: in-memory and per process, so a restart forgets it; fine for one API process.
    sent = request.app.state.manage_sent
    if now - sent.get(email, datetime.min.replace(tzinfo=UTC)) >= MANAGE_EVERY and await asyncio.to_thread(
        alert_store.count_by_email, email
    ):
        sent[email] = now
        await alerts.send_manage(body.email, body.language)
    return {"status": "sent"}


@app.get("/api/alerts/manage/{token}", response_class=HTMLResponse)
def alert_manage_page(
    token: str, alerts: AlertServiceDep, alert_store: AlertStoreDep, service: SensorServiceDep,
) -> HTMLResponse:
    payload = alerts.verify(token, AlertAction.manage)
    if payload is None:
        return HTMLResponse(INVALID_PAGE, 400)
    email = payload["email"]
    email_alerts = alert_store.list_by_email(email)
    labels = service.get_labels([a.sensor for a in email_alerts])
    return HTMLResponse(alert_text.manage_page(payload["language"], email, email_alerts, labels))


@app.post("/api/alerts/manage/{token}")
def alert_manage(
    token: str,
    request: Request,
    alerts: AlertServiceDep,
    alert_store: AlertStoreDep,
    alert: Annotated[str | None, Query(description="The alert to stop; all of them when left out")] = None,
) -> Response:
    payload = alerts.verify(token, AlertAction.manage)
    if payload is None:
        return HTMLResponse(INVALID_PAGE, 400)
    alert_store.delete_by_email(payload["email"], alert)
    # Back to the list, as a GET, so reloading doesn't post again.
    return RedirectResponse(request.url.path, status_code=303)


# The app has no accounts: its alerts belong to the install that holds the token.


@app.post("/api/alerts/push", status_code=201)
def post_push_alert(
    body: AlertRule,
    token: PushTokenDep,
    alerts: PushServiceDep,
    alert_store: AlertStoreDep,
    service: SensorServiceDep,
) -> dict[str, str]:
    """Start an alert on this install. Holding the token is the consent, so there's nothing to confirm."""
    if not service.list_sensors(names=[body.sensor]).sensors:
        raise HTTPException(status_code=422, detail=f"Unknown sensor {body.sensor!r}")
    if alert_store.count_by_token(token) >= MAX_ALERTS:
        raise HTTPException(status_code=409, detail=f"At most {MAX_ALERTS} alerts per install")

    alert = Alert(id=uuid.uuid4().hex, push_token=token, confirmed=True, **body.model_dump())
    alert_store.create(alert)
    return {"id": alert.id}


@app.get("/api/alerts/push")
def get_push_alerts(token: PushTokenDep, alert_store: AlertStoreDep) -> list[PushAlert]:
    """This install's alerts."""
    return [PushAlert.model_validate(alert.model_dump()) for alert in alert_store.list_by_token(token)]


@app.put("/api/alerts/push")
def put_push_token(
    body: PushTokenUpdate, token: PushTokenDep, alerts: PushServiceDep, alert_store: AlertStoreDep,
) -> dict[str, int]:
    """Move this install's alerts to its new token, which FCM hands out whenever it feels like it."""
    return {"moved": alert_store.set_token(token, body.push_token)}


@app.delete("/api/alerts/push/{alert_id}", status_code=204)
def delete_push_alert(alert_id: str, token: PushTokenDep, alert_store: AlertStoreDep) -> Response:
    """Stop one of this install's alerts; another install's token can't reach it."""
    if not alert_store.delete_by_token(token, alert_id):
        raise HTTPException(status_code=404, detail="Unknown alert")
    return Response(status_code=204)


def get_firmware_store() -> FirmwareStore:
    return FirmwareStore.from_env()


def get_firmware_publisher() -> Callable[[str, FirmwareManifest], None]:
    return publish_manifest


FirmwareStoreDep = Annotated[FirmwareStore, Depends(get_firmware_store)]
BoardPath = Annotated[str, Path(pattern=NAME_PATTERN)]
VersionPath = Annotated[str, Path(pattern=NAME_PATTERN)]


@app.put("/api/firmware/{board}/{version}.bin", status_code=201, dependencies=[Depends(bearer_token("FIRMWARE_TOKEN"))])
async def put_firmware(
    request: Request,
    board: BoardPath,
    version: VersionPath,
    store: FirmwareStoreDep,
    publish: Annotated[Callable[[str, FirmwareManifest], None], Depends(get_firmware_publisher)],
    signature: Annotated[str, Header(alias="X-Firmware-Signature", description="Base64 signature, see FirmwareManifest")],
) -> FirmwareManifest:
    """Store a board's image, sent as the request body, and offer it to the boards as their latest."""
    # Checked for shape only: the boards verify it, against the key only they and CI hold.
    try:
        valid = len(b64decode(signature, validate=True)) == SIGNATURE_BYTES
    except binascii.Error:
        valid = False
    if not valid:
        raise HTTPException(status_code=422, detail=f"Signature is not {SIGNATURE_BYTES} bytes of base64")
    data = await request.body()
    if not data or data[0] != ESP_IMAGE_MAGIC:
        raise HTTPException(status_code=422, detail="Not an ESP image")
    if len(data) > MAX_SIZE:
        raise HTTPException(status_code=413, detail=f"Image is larger than the {MAX_SIZE} byte app slot")
    try:
        manifest = await asyncio.to_thread(store.add, board, version, data, signature)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    try:
        await asyncio.to_thread(publish, board, manifest)
    except Exception as e:
        # Stored but not offered: uploading again publishes it.
        logger.exception("Failed to publish the firmware manifest for %s", board)
        raise HTTPException(status_code=502, detail="Stored, but failed to publish the manifest") from e
    return manifest


@app.get("/api/firmware/{board}")
def get_firmware(board: BoardPath, store: FirmwareStoreDep) -> FirmwareManifest:
    """The board's latest image: version, sha256, size and url."""
    if (manifest := store.manifest(board)) is None:
        raise HTTPException(status_code=404, detail="Unknown board")
    return manifest


@app.get("/api/firmware/{board}/{version}.bin", response_class=FileResponse)
def get_firmware_image(board: BoardPath, version: VersionPath, store: FirmwareStoreDep) -> FileResponse:
    if (path := store.image(board, version)) is None:
        raise HTTPException(status_code=404, detail="Unknown image")
    return FileResponse(path, media_type="application/octet-stream")


@app.exception_handler(Exception)
async def exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception at %s", request.url)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error"},
    )


Instrumentator(
    should_group_status_codes=True,
    should_ignore_untemplated=True,
    excluded_handlers=["/metrics"],
).instrument(app)


# Not under /api/, so nginx doesn't expose it: only the tarameteo network can scrape it.
@app.get("/metrics", include_in_schema=False)
def get_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/health", include_in_schema=False)
def get_health() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok"}
