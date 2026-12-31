"""Weather alert schemas and store."""

from datetime import datetime
from enum import StrEnum
from typing import Literal, cast

from attrs import define
from pydantic import BaseModel, EmailStr, Field, model_validator
from sqlalchemy import CursorResult, Executable, delete, func, select, update
from sqlalchemy.orm import Session as DBSession

from tarameteo.models import Alert as AlertRow


class Condition(StrEnum):
    above = "above"
    below = "below"


# "offline": no reading for more than threshold hours.
AlertField = Literal["temperature", "humidity", "pressure", "rain", "snow", "offline"]

# Sensor readings are only looked this far back, so an offline alert can't wait longer.
OFFLINE_MAX_HOURS = 30 * 24

Language = Literal["en", "fr"]


class Alert(BaseModel):
    """A weather alert (API representation)."""

    id: str
    # Exactly one recipient: an address to email, or an FCM token to push to.
    email: EmailStr | None = None
    push_token: str | None = None
    sensor: str
    field: AlertField
    condition: Condition
    threshold: float
    language: Language = "en"
    confirmed: bool = False
    triggered: bool = False
    created_at: datetime | None = None
    last_triggered_at: datetime | None = None

    @model_validator(mode="after")
    def _one_recipient(self) -> Alert:
        if bool(self.email) == bool(self.push_token):
            raise ValueError("An alert needs either an email or a push token, not both")
        return self


class AlertRule(BaseModel):
    """What to watch for, without who to tell."""

    sensor: str
    field: AlertField
    condition: Condition
    threshold: float = Field(description='For "offline", hours without a reading; the condition must be "above"')
    language: Language = "en"

    @model_validator(mode="after")
    def _check_offline(self) -> AlertRule:
        if self.field == "offline" and (self.condition != Condition.above or not 1 <= self.threshold <= OFFLINE_MAX_HOURS):
            raise ValueError(f'An offline alert needs condition "above" and 1 to {OFFLINE_MAX_HOURS} hours')
        return self


class AlertCreate(AlertRule):
    """Payload for creating a new alert to email."""

    email: EmailStr


class PushAlert(AlertRule):
    """An alert as the app that holds its token sees it: no recipient, it knows its own."""

    id: str
    triggered: bool = False


class PushTokenUpdate(BaseModel):
    """The install's new token, once FCM replaces the one in the X-Push-Token header."""

    push_token: str = Field(max_length=512)


class ManageRequest(BaseModel):
    """Payload for emailing a link to manage an address's alerts."""

    email: EmailStr
    language: Language = "en"


def _same_email(email: str):
    # People don't type their address the same way twice.
    return func.lower(AlertRow.email) == email.lower()


@define(frozen=True)
class AlertStore:
    """SQLAlchemy-backed alert persistence."""

    db: DBSession

    def create(self, alert: Alert) -> None:
        row = AlertRow(
            id=alert.id,
            email=alert.email,
            push_token=alert.push_token,
            sensor=alert.sensor,
            field=alert.field,
            condition=alert.condition,
            threshold=alert.threshold,
            language=alert.language,
            confirmed=alert.confirmed,
        )
        self.db.add(row)
        self.db.commit()

    def confirm(self, alert_id: str) -> bool:
        return self._write(
            update(AlertRow)
            .where(AlertRow.id == alert_id, AlertRow.confirmed == False)  # noqa: E712
            .values(confirmed=True)
        ) > 0

    def delete(self, alert_id: str) -> bool:
        return self._write(delete(AlertRow).where(AlertRow.id == alert_id)) > 0

    def delete_unconfirmed(self, before: datetime) -> None:
        """Drop alerts whose confirm link has expired."""
        self.db.execute(
            delete(AlertRow).where(AlertRow.confirmed == False, AlertRow.created_at < before)  # noqa: E712
        )
        self.db.commit()

    def count_by_email(self, email: str, *, confirmed: bool | None = None) -> int:
        query = select(func.count()).select_from(AlertRow).where(_same_email(email))
        if confirmed is not None:
            query = query.where(AlertRow.confirmed == confirmed)
        return self.db.execute(query).scalar_one()

    def list_by_email(self, email: str) -> list[Alert]:
        return self._list_for(_same_email(email))

    def delete_by_email(self, email: str, alert_id: str | None = None) -> int:
        """Delete one of the email's alerts, or all of them."""
        return self._delete_for(_same_email(email), alert_id)

    # An email alert's push_token is NULL, which never equals a token, so these can't touch one.
    def count_by_token(self, token: str) -> int:
        return self.db.execute(
            select(func.count()).select_from(AlertRow).where(AlertRow.push_token == token)
        ).scalar_one()

    def list_by_token(self, token: str) -> list[Alert]:
        return self._list_for(AlertRow.push_token == token)

    def set_token(self, old: str, new: str) -> int:
        """Point the token's alerts at the new token FCM gave the install."""
        return self._write(update(AlertRow).where(AlertRow.push_token == old).values(push_token=new))

    def delete_by_token(self, token: str, alert_id: str | None = None) -> int:
        """Delete one of the token's alerts, or all of them (the install is gone)."""
        return self._delete_for(AlertRow.push_token == token, alert_id)

    def get(self, alert_id: str) -> Alert | None:
        row = self.db.execute(
            select(AlertRow).where(AlertRow.id == alert_id)
        ).scalar_one_or_none()
        return self._row_to_alert(row) if row else None

    def list_by_sensor(self, sensor: str) -> list[Alert]:
        rows = self.db.execute(
            select(AlertRow).where(AlertRow.sensor == sensor, AlertRow.confirmed == True)  # noqa: E712
        ).scalars().all()
        return [self._row_to_alert(row) for row in rows]

    def list_offline(self) -> list[Alert]:
        """Confirmed offline alerts that haven't fired yet."""
        rows = self.db.execute(
            select(AlertRow).where(
                AlertRow.field == "offline", AlertRow.confirmed == True, AlertRow.triggered == False  # noqa: E712
            )
        ).scalars().all()
        return [self._row_to_alert(row) for row in rows]

    def set_triggered(self, alert_id: str, triggered: bool, at: datetime | None = None) -> bool:
        """Flip the alert to triggered or back; False when another check already did."""
        values: dict[str, bool | datetime] = {"triggered": triggered}
        if at is not None:
            values["last_triggered_at"] = at
        query = update(AlertRow).where(AlertRow.id == alert_id, AlertRow.triggered == (not triggered))
        return self._write(query.values(**values)) == 1

    def _list_for(self, recipient) -> list[Alert]:
        rows = self.db.execute(
            select(AlertRow).where(recipient).order_by(AlertRow.sensor, AlertRow.created_at)
        ).scalars().all()
        return [self._row_to_alert(row) for row in rows]

    def _delete_for(self, recipient, alert_id: str | None) -> int:
        query = delete(AlertRow).where(recipient)
        if alert_id is not None:
            query = query.where(AlertRow.id == alert_id)
        return self._write(query)

    def _write(self, statement: Executable) -> int:
        """Run an UPDATE or DELETE and commit; the number of rows it matched."""
        result = cast(CursorResult, self.db.execute(statement))
        self.db.commit()
        return result.rowcount

    @staticmethod
    def _row_to_alert(row: AlertRow) -> Alert:
        return Alert.model_validate(row, from_attributes=True)
