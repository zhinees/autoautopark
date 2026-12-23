"""Diagnostics download, safe to attach to a public issue."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .manager import AutoAutoParkEntry

REDACT = {
    "latitude",
    "longitude",
    "zone",
    "user",
    "vehicle",
    "person",
    "device_tracker",
    "notify_action",
    "provider_url",
    "excluded_zones",
    "gear_entity",
    "lock_entity",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AutoAutoParkEntry
) -> dict[str, Any]:
    """Return state without places, names or entity ids."""
    manager = entry.runtime_data
    zones = manager.zone_store
    memory = manager.engine.m.to_dict()
    # Reasons can name a zone; keep only the part before the name.
    memory["reason"] = memory["reason"].split(":")[0]
    return {
        "config": async_redact_data(manager.conf, REDACT),
        "memory": async_redact_data(memory, REDACT),
        "never_ask_places": len(manager.exclusions),
        "last_error": bool(manager.last_error),
        "parking_data": {
            "areas": len(zones.zones) if zones.zones else 0,
            "date": zones.zones.date if zones.zones else None,
            "error": zones.last_error,
        },
        "log": [{**item, "reason": item["reason"].split(":")[0]} for item in manager.log],
    }
