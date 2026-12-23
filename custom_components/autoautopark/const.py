"""Constants."""

from urllib.parse import quote

DOMAIN = "autoautopark"

CONF_PERSON = "person"
CONF_TRACKER = "device_tracker"
CONF_NOTIFY = "notify_action"
CONF_LANGUAGE = "language"
CONF_STOP_CRITICAL = "stop_critical"
CONF_PROVIDER = "provider"
CONF_PROVIDER_URL = "provider_url"
CONF_VEHICLE = "vehicle"
CONF_ZONES = "excluded_zones"

CONF_GEAR = "gear_entity"
CONF_LOCK = "lock_entity"

CONF_ZONE_FILTER = "zone_filter"
CONF_EVENT_LOG = "event_log"

SERVICE_SIGNAL = "signal"
SERVICE_UPDATE_DATA = "update_parking_data"

PROVIDERS = ["Q-Park", "EasyPark"]  # Any other name can be typed in.
DATA_MAX_AGE_DAYS = 7


def provider_url(provider: str, custom: str | None = None) -> str:
    """Address behind the "Open" button.

    By default this runs an Apple Shortcut that opens the app, because no parking app
    documents a public link of its own.
    """
    name = quote(f"AutoAutoPark Open {provider}")
    return custom or f"shortcuts://run-shortcut?name={name}"
