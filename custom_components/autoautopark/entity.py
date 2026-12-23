"""Shared entity base."""

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .manager import AutoAutoParkEntry


class AutoAutoParkEntity(Entity):
    """Entity of one driver and vehicle."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: AutoAutoParkEntry, key: str) -> None:
        """Initialise."""
        self.manager = entry.runtime_data
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Follow the manager."""
        self.async_on_remove(self.manager.async_add_listener(self.async_write_ha_state))
