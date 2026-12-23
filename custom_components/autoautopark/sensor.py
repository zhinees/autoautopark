"""Sensors. They never contain coordinates, because attributes end up in the history."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .engine import Paid, SessionStatus, State
from .entity import AutoAutoParkEntity
from .manager import AutoAutoParkEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AutoAutoParkEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    async_add_entities(
        [
            StateSensor(entry, "state"),
            SessionSensor(entry, "session"),
            StartedSensor(entry, "session_started"),
            ZoneSensor(entry, "parking_zone"),
        ]
    )


class StateSensor(AutoAutoParkEntity, SensorEntity):
    """State of the engine, with the reason for it."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [s.value for s in State]

    @property
    def native_value(self) -> str:
        """Return the state."""
        return self.manager.engine.m.state.value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Explain the last decision."""
        m = self.manager.engine.m
        return {
            "reason": m.reason,
            "evidence": m.evidence,
            "score": m.score,
            "threshold": m.threshold,
            "last_error": self.manager.last_error,
        }


class SessionSensor(AutoAutoParkEntity, SensorEntity):
    """What is known about the parking session."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["none", "stop_reminder_open", *(s.value for s in SessionStatus)]

    @property
    def native_value(self) -> str:
        """Return the session status."""
        m = self.manager.engine.m
        if m.closing:
            return "stop_reminder_open"
        return m.session.status.value if m.session else "none"


class StartedSensor(AutoAutoParkEntity, SensorEntity):
    """When the car was parked for the current session."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        """Return the start."""
        session = self.manager.engine.m.session
        return dt_util.utc_from_timestamp(session.started_at) if session else None


class ZoneSensor(AutoAutoParkEntity, SensorEntity):
    """What the RDW data says about the place where the car is parked."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [p.value for p in Paid]

    @property
    def native_value(self) -> str | None:
        """Return the verdict, or None while driving."""
        return self.manager.engine.m.zone_verdict

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Show how fresh the data is."""
        store = self.manager.zone_store
        return {
            "data_date": store.zones.date if store.zones else None,
            "paid_areas": len(store.zones) if store.zones else 0,
            "download_error": store.last_error,
        }
