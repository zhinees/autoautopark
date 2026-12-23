"""Buttons to confirm by hand what no parking app reports."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import AutoAutoParkEntity
from .manager import AutoAutoParkEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AutoAutoParkEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons."""
    async_add_entities(
        [
            ConfirmButton(entry, "confirm_started"),
            ConfirmButton(entry, "confirm_stopped"),
            UnmuteButton(entry, "unmute"),
            TestButton(entry, "test_notification"),
            PracticeButton(entry, "practice_trip"),
        ]
    )


class ConfirmButton(AutoAutoParkEntity, ButtonEntity):
    """Records that the user started or stopped parking. Starts or stops nothing."""

    async def async_press(self) -> None:
        """Record it."""
        await self.manager.async_confirm(self.translation_key == "confirm_started")


class UnmuteButton(AutoAutoParkEntity, ButtonEntity):
    """Takes back "not again today"."""

    async def async_press(self) -> None:
        """Turn questions on."""
        await self.manager.async_unmute()


class TestButton(AutoAutoParkEntity, ButtonEntity):
    """Sends a test notification."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        """Send it."""
        await self.manager.async_test_notification()


class PracticeButton(AutoAutoParkEntity, ButtonEntity):
    """Starts a practice trip with real notifications."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        """Start it."""
        await self.manager.async_practice()
