"""Setup screens."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, selector as sel
from homeassistant.util import slugify
import voluptuous as vol

from .const import (
    CONF_EVENT_LOG,
    CONF_GEAR,
    CONF_LANGUAGE,
    CONF_LOCK,
    CONF_NOTIFY,
    CONF_PERSON,
    CONF_PROVIDER,
    CONF_PROVIDER_URL,
    CONF_STOP_CRITICAL,
    CONF_TRACKER,
    CONF_VEHICLE,
    CONF_ZONE_FILTER,
    CONF_ZONES,
    DOMAIN,
    PROVIDERS,
)
from .engine import Settings

DEFAULTS = Settings()
ZONE_FILTERS = ["off", "paid_hours", "paid_zones"]


def _entity(domain: str, **kwargs: Any) -> sel.EntitySelector:
    return sel.EntitySelector(sel.EntitySelectorConfig(domain=domain, **kwargs))


def _number(low: int, high: int, unit: str | None = None) -> sel.NumberSelector:
    config = sel.NumberSelectorConfig(
        min=low, max=high, step=1, mode=sel.NumberSelectorMode.BOX
    )
    if unit:
        config["unit_of_measurement"] = unit
    return sel.NumberSelector(config)


def _choice(options: list[str], key: str | None = None, custom: bool = False) -> Any:
    config = sel.SelectSelectorConfig(
        options=options, custom_value=custom, mode=sel.SelectSelectorMode.DROPDOWN
    )
    if key:
        config["translation_key"] = key
    return sel.SelectSelector(config)


def _notify_actions(hass: HomeAssistant) -> list[str]:
    actions = hass.services.async_services_for_domain("notify")
    return sorted(a for a in actions if a.startswith("mobile_app_"))


def _suggest_notify(hass: HomeAssistant, tracker: str) -> str | None:
    """Find the notify action of the phone that owns the tracker."""
    entity = er.async_get(hass).async_get(tracker)
    if entity is None or entity.config_entry_id is None:
        return None
    entry = hass.config_entries.async_get_entry(entity.config_entry_id)
    if entry is None or entry.domain != "mobile_app":
        return None
    name = slugify(f"mobile_app_{entry.data.get('device_name', entry.title)}")
    return name if name in _notify_actions(hass) else None


def _near_netherlands(hass: HomeAssistant) -> bool:
    """Whether the RDW data can be of use. The country setting is often wrong."""
    return 50.7 < hass.config.latitude < 53.6 and 3.3 < hass.config.longitude < 7.3


def _phone_fields(hass: HomeAssistant) -> dict[Any, Any]:
    return {
        vol.Required(CONF_NOTIFY): _choice(_notify_actions(hass)),
        vol.Required(CONF_LANGUAGE): _choice(["nl", "en"], "language"),
        vol.Required(CONF_PROVIDER): _choice(PROVIDERS, custom=True),
        vol.Optional(CONF_ZONES, default=[]): _entity("zone", multiple=True),
    }


class AutoAutoParkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a driver with a vehicle."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise."""
        self._data: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask who drives what."""
        if user_input is not None:
            vehicle = user_input[CONF_VEHICLE] = user_input[CONF_VEHICLE].strip()
            await self.async_set_unique_id(
                f"{user_input[CONF_PERSON]}_{slugify(vehicle)}"
            )
            self._abort_if_unique_id_configured()
            self._data = user_input
            return await self.async_step_phone()
        schema = vol.Schema(
            {
                vol.Required(CONF_PERSON): _entity("person"),
                vol.Required(CONF_TRACKER): _entity(
                    "device_tracker", integration="mobile_app"
                ),
                vol.Required(CONF_VEHICLE, default="Auto"): sel.TextSelector(),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_phone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask how to reach the driver, and where not to."""
        if not _notify_actions(self.hass):
            return self.async_abort(reason="no_mobile_app")
        if user_input is not None:
            person = self.hass.states.get(self._data[CONF_PERSON])
            name = person.name if person else self._data[CONF_PERSON]
            return self.async_create_entry(
                title=f"{name} – {self._data[CONF_VEHICLE]}",
                data=self._data,
                options=user_input,
            )
        suggested = {
            CONF_NOTIFY: _suggest_notify(self.hass, self._data[CONF_TRACKER]),
            CONF_LANGUAGE: "nl",
            CONF_PROVIDER: PROVIDERS[0],
            CONF_ZONES: ["zone.home"],
            CONF_ZONE_FILTER: "paid_hours" if _near_netherlands(self.hass) else "off",
        }
        fields = _phone_fields(self.hass) | {
            vol.Required(CONF_ZONE_FILTER): _choice(ZONE_FILTERS, "zone_filter")
        }
        return self.async_show_form(
            step_id="phone",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(fields), suggested
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry) -> AutoAutoParkOptionsFlow:
        """Return the options flow."""
        return AutoAutoParkOptionsFlow()


class AutoAutoParkOptionsFlow(OptionsFlowWithReload):
    """Change settings."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["phone", "detection", "vehicle", "zones", "places"],
        )

    def _form(
        self, step: str, fields: dict[Any, Any], user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Show a page, or merge its answers into the options."""
        options = dict(self.config_entry.options)
        if user_input is not None:
            # A cleared optional field is missing from user_input: drop it.
            options = {k: v for k, v in options.items() if k not in fields}
            return self.async_create_entry(data={**options, **user_input})
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(vol.Schema(fields), options),
        )

    async def async_step_phone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Phone, language, provider and excluded zones."""
        fields = _phone_fields(self.hass) | {
            vol.Optional(CONF_PROVIDER_URL): sel.TextSelector(),
            vol.Required(CONF_STOP_CRITICAL, default=True): sel.BooleanSelector(),
        }
        return self._form("phone", fields, user_input)

    async def async_step_detection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Thresholds."""
        d = DEFAULTS
        fields = {
            vol.Required("parking_confirm_s", default=d.parking_confirm_s): _number(
                15, 600, "s"
            ),
            vol.Required("departure_distance_m", default=d.departure_distance_m): _number(
                50, 1000, "m"
            ),
            vol.Required("parking_threshold", default=d.parking_threshold): _number(
                20, 120
            ),
            vol.Required("departure_threshold", default=d.departure_threshold): _number(
                20, 150
            ),
            vol.Required("start_repeats", default=d.start_repeats): _number(0, 12),
            vol.Required("start_repeat_s", default=d.start_repeat_s): _number(
                120, 7200, "s"
            ),
            vol.Required("remind_later_s", default=d.remind_later_s): _number(
                60, 7200, "s"
            ),
            vol.Required(
                "remind_when_location_unknown", default=d.remind_when_location_unknown
            ): sel.BooleanSelector(),
            vol.Required(
                "remind_stop_unanswered", default=d.remind_stop_unanswered
            ): sel.BooleanSelector(),
            vol.Required(
                "stop_when_stationary", default=d.stop_when_stationary
            ): sel.BooleanSelector(),
            vol.Required(CONF_EVENT_LOG, default=False): sel.BooleanSelector(),
        }
        return self._form("detection", fields, user_input)

    async def async_step_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optional car entities."""
        fields = {
            vol.Optional(CONF_GEAR): _entity("sensor"),
            vol.Optional(CONF_LOCK): _entity("lock"),
        }
        return self._form("vehicle", fields, user_input)

    async def async_step_zones(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optional Dutch parking zones."""
        fields = {
            vol.Required(CONF_ZONE_FILTER, default="off"): _choice(
                ZONE_FILTERS, "zone_filter"
            ),
        }
        return self._form("zones", fields, user_input)

    async def async_step_places(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove places from the never-ask list."""
        manager = self.config_entry.runtime_data
        if user_input is not None:
            await manager.async_remove_exclusions(user_input["keep"])
            return self.async_create_entry(data=dict(self.config_entry.options))
        places = [
            sel.SelectOptionDict(
                value=p["id"],
                label=f"{p['id'][:4]}-{p['id'][4:6]}-{p['id'][6:8]} "
                f"({p['latitude']:.4f}, {p['longitude']:.4f})",
            )
            for p in manager.exclusions
        ]
        field = sel.SelectSelector(
            sel.SelectSelectorConfig(
                options=places, multiple=True, mode=sel.SelectSelectorMode.LIST
            )
        )
        schema = vol.Schema(
            {vol.Required("keep", default=[p["value"] for p in places]): field}
        )
        return self.async_show_form(step_id="places", data_schema=schema)
