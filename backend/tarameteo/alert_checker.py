"""Alert emails and pushes: threshold checks on readings, and the links in every alert email."""

import asyncio
import logging
import os
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from attrs import define

from tarameteo import alert_text
from tarameteo.alerts import OFFLINE_MAX_HOURS, Alert, AlertStore, Condition
from tarameteo.db import SessionLocal
from tarameteo.metrics import ALERTS_SENT
from tarameteo.notifier import Notifier, Unregistered
from tarameteo.readings import (
    AGGREGATE_MEASUREMENT,
    LABEL_TAG,
    MEASUREMENT,
    SENSOR_TAG,
    AggregateReading,
    Reading,
)
from tarameteo.tokens import sign_token, verify_token
from tarameteo.ts import TSPoint, TSReader

logger = logging.getLogger(__name__)

# How far back past the threshold a value must go to count as normal again, so a reading
# wobbling around the threshold doesn't notify each time it crosses.
MARGINS = {"temperature": 1.0, "humidity": 5.0, "pressure": 1.0, "rain": 1.0, "snow": 1.0}

CONFIRM_EXPIRY = timedelta(days=1)
# The manage link in alert emails lasts longer than a requested one: the email may be read days later.
ALERT_MANAGE_EXPIRY = timedelta(days=7)
MANAGE_EXPIRY = timedelta(hours=1)


class AlertAction(StrEnum):
    """What an email link does: its path under /api/alerts/, and the action its token is signed for."""

    confirm = "confirm"
    unsubscribe = "unsubscribe"
    manage = "manage"


def _crossed(value: float, alert: Alert) -> bool:
    return value > alert.threshold if alert.condition == Condition.above else value < alert.threshold


def _value(reading: Reading, alert: Alert) -> float | None:
    # A daily aggregate crosses "above" with its maximum and "below" with its minimum; rain and snow are totals.
    if isinstance(reading, AggregateReading) and alert.field not in ("rain", "snow"):
        return getattr(reading, f"{alert.field}_{'max' if alert.condition == Condition.above else 'min'}")
    return getattr(reading, alert.field, None)


def _cleared(value: float, alert: Alert) -> bool:
    margin = MARGINS[alert.field]
    if alert.condition == Condition.above:
        return value <= alert.threshold - margin
    return value >= alert.threshold + margin


@define(frozen=True)
class AlertService:
    """Sends every alert email or push, and signs and verifies the links in the emails."""

    # One of the two can be missing: a deployment may send only email, or only push.
    notifier: Notifier | None
    secret: str
    base_url: str
    push: Notifier | None = None

    @classmethod
    def from_env(cls, notifier: Notifier | None, push: Notifier | None, env=os.environ) -> AlertService:
        return cls(notifier, env["ALERT_SECRET"], env["ALERT_BASE_URL"].rstrip("/"), push)

    def _url(self, action: AlertAction, payload: dict, expires_in: timedelta | None = None) -> str:
        token = sign_token({**payload, "action": action}, self.secret, expires_in=expires_in.total_seconds() if expires_in else None)
        return f"{self.base_url}/api/alerts/{action}/{token}"

    def verify(self, token: str, action: AlertAction) -> dict | None:
        """The token's payload, if it's valid and signed for this action."""
        payload = verify_token(token, self.secret)
        return payload if payload and payload.get("action") == action else None

    async def send_confirm(self, alert: Alert, label: str | None = None) -> None:
        # EmailServiceDep checks for the notifier, and confirm alerts are email alerts.
        if self.notifier is None or alert.email is None:
            raise RuntimeError("Confirm emails need an email notifier and an email alert")
        url = self._url(AlertAction.confirm, {"alert_id": alert.id}, CONFIRM_EXPIRY)
        await self.notifier.send(alert.email, *alert_text.email(alert, "confirm", url, label=label))

    async def send_manage(self, email: str, language: str) -> None:
        if self.notifier is None:
            raise RuntimeError("Email alerts not configured")
        url = self._url(AlertAction.manage, {"email": email.lower(), "language": language}, MANAGE_EXPIRY)
        text = alert_text.TEXT[language]
        await self.notifier.send(email, text["manage_subject"], text["manage_body"].format(url=url))

    async def _notify(
        self, alert: Alert, key: str, value: float | None, alert_store: AlertStore, label: str | None,
    ) -> None:
        # The token is a secret, so it stays out of the logs; the app unsubscribes in-app, not by link.
        who = alert.email or "push"
        channel = "push" if alert.push_token else "email"
        recipient: str | None
        if alert.push_token:
            notifier, recipient, headers = self.push, alert.push_token, None
            subject, body = alert_text.push(alert, key, value, label)
        else:
            notifier, recipient = self.notifier, alert.email
            url = self._url(AlertAction.unsubscribe, {"alert_id": alert.id})
            manage = self._url(AlertAction.manage, {"email": who.lower(), "language": alert.language}, ALERT_MANAGE_EXPIRY)
            subject, body = alert_text.email(alert, key, url, value, manage, label)
            # One-click unsubscribe (RFC 8058): the mail client POSTs to the URL.
            headers = {"List-Unsubscribe": f"<{url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
        if notifier is None or recipient is None:
            ALERTS_SENT.labels(channel, "failed").inc()
            logger.error("Alert %s can't be sent: no notifier for %s", alert.id, who)
            return
        # Claimed before sending, so two readings at once can't both send it.
        triggered = key in ("alert", "offline")
        at = datetime.now(UTC) if triggered else None
        if not await asyncio.to_thread(alert_store.set_triggered, alert.id, triggered, at):
            return
        try:
            await notifier.send(recipient, subject, body, headers)
        except Unregistered:
            # The install is gone, so none of its alerts can ever be delivered.
            dropped = await asyncio.to_thread(alert_store.delete_by_token, recipient)
            logger.info("Dropped %d alerts of an unregistered install", dropped)
            return
        except Exception:
            # Back to the old state, so the next check tries again.
            await asyncio.to_thread(alert_store.set_triggered, alert.id, not triggered)
            ALERTS_SENT.labels(channel, "failed").inc()
            logger.exception("Failed to send alert %s to %s", alert.id, who)
            return
        ALERTS_SENT.labels(channel, "sent").inc()
        logger.info("Alert %s sent %s to %s", alert.id, key, who)

    async def check(self, reading: Reading, alert_store: AlertStore) -> None:
        """Notify once when a value crosses its threshold, and once when it's back to normal."""
        for alert in await asyncio.to_thread(alert_store.list_by_sensor, reading.sensor):
            if alert.field == "offline":
                # Sources re-send their last reading on startup, so only a recent one means it's back.
                if alert.triggered and datetime.now(UTC) - reading.timestamp <= timedelta(hours=alert.threshold):
                    await self._notify(alert, "online", None, alert_store, reading.label)
                continue
            value = _value(reading, alert)
            if value is None:
                continue
            if not alert.triggered and _crossed(value, alert):
                await self._notify(alert, "alert", value, alert_store, reading.label)
            elif alert.triggered and _cleared(value, alert):
                await self._notify(alert, "normal", value, alert_store, reading.label)

    async def check_offline(self, last_seen: dict[str, TSPoint], alert_store: AlertStore) -> None:
        """Notify once when a sensor's last reading is older than its alert's hours; check() says when it's back."""
        now = datetime.now(UTC)
        for alert in await asyncio.to_thread(alert_store.list_offline):
            seen = last_seen.get(alert.sensor)
            hours = (now - seen.timestamp).total_seconds() / 3600 if seen else alert.threshold
            if seen is None or hours > alert.threshold:
                label = seen.tags.get(LABEL_TAG) if seen else None
                await self._notify(alert, "offline", round(hours), alert_store, label)

    async def check_reading(self, reading: Reading) -> None:
        """Check a reading against its sensor's alerts in a session of its own."""
        db = SessionLocal()
        try:
            await self.check(reading, AlertStore(db))
        finally:
            db.close()


OFFLINE_EVERY = timedelta(minutes=10)


def last_seen(ts_reader: TSReader, start: datetime) -> dict[str, TSPoint]:
    """Each sensor's latest point, live or aggregate."""
    seen: dict[str, TSPoint] = {}
    for measurement in (MEASUREMENT, AGGREGATE_MEASUREMENT):
        for p in ts_reader.last_points(measurement=measurement, start=start):
            name = p.tags.get(SENSOR_TAG)
            if name and (name not in seen or p.timestamp > seen[name].timestamp):
                seen[name] = p
    return seen


async def run_offline_checks(alerts: AlertService, ts_reader: TSReader) -> None:
    """Check offline alerts every few minutes, until cancelled."""
    while True:
        try:
            # NOTE: reads every sensor's last point each time; query only alerted sensors if that gets slow.
            seen = await asyncio.to_thread(last_seen, ts_reader, datetime.now(UTC) - timedelta(hours=OFFLINE_MAX_HOURS))
            db = SessionLocal()
            try:
                await alerts.check_offline(seen, AlertStore(db))
            finally:
                db.close()
        except Exception:
            logger.exception("Failed to check offline alerts")
        await asyncio.sleep(OFFLINE_EVERY.total_seconds())
