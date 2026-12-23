"""AutoAutoPark: reminders to start and stop paid parking."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.hass_dict import HassKey
import voluptuous as vol

from .const import (
    CONF_PERSON,
    CONF_VEHICLE,
    CONF_ZONE_FILTER,
    CONF_ZONE_RADIUS,
    DOMAIN,
    SERVICE_SIGNAL,
    SERVICE_UPDATE_DATA,
)
from .engine import Signal
from .manager import AutoAutoParkEntry, Manager
from .zone_store import ZoneStore

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BUTTON, Platform.SENSOR]
ZONES: HassKey[ZoneStore] = HassKey(DOMAIN)

SIGNAL_SCHEMA = vol.Schema(
    {
        vol.Required("signal"): vol.Coerce(Signal),
        vol.Optional("driver"): cv.entity_id,
        vol.Optional("vehicle"): cv.string,
    }
)


async def _find_manager(hass: HomeAssistant, call: ServiceCall) -> Manager:
    """Work out whose signal this is, from the signed-in user where possible."""
    entries: list[AutoAutoParkEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    driver = call.data.get("driver")
    user = (
        await hass.auth.async_get_user(call.context.user_id)
        if call.context.user_id
        else None
    )
    own = []
    if user:
        own = [
            e
            for e in entries
            if (person := hass.states.get(e.data[CONF_PERSON]))
            and person.attributes.get("user_id") == user.id
        ]
    if driver:
        found = [e for e in entries if e.data[CONF_PERSON] == driver]
        if user and not user.is_admin and any(e not in own for e in found):
            raise Unauthorized(context=call.context)
    elif user:
        found = own
    else:
        found = entries
    if vehicle := call.data.get("vehicle"):
        found = [
            e for e in found if e.data[CONF_VEHICLE].casefold() == vehicle.casefold()
        ]
    if len(found) == 1:
        return found[0].runtime_data
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="no_driver" if not found else "many_drivers",
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""
    zones = hass.data[ZONES] = ZoneStore(hass)

    async def handle_signal(call: ServiceCall) -> ServiceResponse:
        manager = await _find_manager(hass, call)
        await manager.async_signal(call.data["signal"])
        return {"state": manager.engine.m.state.value} if call.return_response else None

    async def handle_update(call: ServiceCall) -> ServiceResponse:
        radius = max(
            (
                e.options.get(CONF_ZONE_RADIUS, 40)
                for e in hass.config_entries.async_entries(DOMAIN)
            ),
            default=40,
        )
        return {"areas": await zones.async_update(radius)}

    hass.services.async_register(
        DOMAIN,
        SERVICE_SIGNAL,
        handle_signal,
        schema=SIGNAL_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_UPDATE_DATA,
        handle_update,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: AutoAutoParkEntry) -> bool:
    """Set up one driver and vehicle."""
    zones = hass.data[ZONES]
    manager = entry.runtime_data = Manager(hass, entry, zones)
    await manager.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if entry.options.get(CONF_ZONE_FILTER, "off") != "off":
        radius = entry.options.get(CONF_ZONE_RADIUS, 40)

        async def refresh(_: Any = None) -> None:
            await zones.async_ensure(radius)
            manager.update_entities()

        entry.async_create_background_task(hass, refresh(), "autoautopark parking data")
        entry.async_on_unload(async_track_time_interval(hass, refresh, timedelta(days=1)))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AutoAutoParkEntry) -> bool:
    """Unload."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: AutoAutoParkEntry) -> None:
    """Delete the stored state, including saved places."""
    await Manager(hass, entry, hass.data[ZONES]).async_remove_data()
