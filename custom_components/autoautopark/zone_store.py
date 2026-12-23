"""Download and cache the RDW parking tables. Only used when the zone filter is on.

Whole tables are fetched on purpose: a query for one place would tell the server
where the user lives or parks.
"""

from __future__ import annotations

from datetime import date, timedelta
import logging
from typing import Any

from aiohttp import ClientError, ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from .const import DATA_MAX_AGE_DAYS, DOMAIN
from .parking_data import BASE_URL, CACHE_VERSION, DATASETS, ParkingZones, build_cache

_LOGGER = logging.getLogger(__name__)
PAGE = 50000


class ZoneStore:
    """Holds the parking zones shared by all drivers."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialise."""
        self.hass = hass
        self.zones: ParkingZones | None = None
        self.last_error: str | None = None
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.parking_data")
        self._loaded = False
        self._busy = False

    async def async_ensure(self, radius_km: float) -> None:
        """Load the cache and refresh it when it is old. Never raises."""
        if not self._loaded:
            self._loaded = True
            cache = await self._store.async_load()
            if cache and cache.get("version") == CACHE_VERSION:
                self.zones = ParkingZones(cache)
        if self.zones:
            age = date.today() - date.fromisoformat(self.zones.date)
            if age < timedelta(days=DATA_MAX_AGE_DAYS):
                return
        try:
            await self.async_update(radius_km)
        except HomeAssistantError as err:
            _LOGGER.warning("Keeping the old parking data: %s", err)

    async def async_update(self, radius_km: float) -> int:
        """Download all tables and rebuild the cache. Returns the number of areas."""
        if self._busy:
            raise HomeAssistantError("An update is already running")
        self._busy = True
        try:
            raw = {name: await self._fetch(name) for name in DATASETS}
            centre = (self.hass.config.latitude, self.hass.config.longitude)
            cache = await self.hass.async_add_executor_job(
                build_cache, raw, date.today(), centre, radius_km
            )
            if not cache["areas"]:
                raise HomeAssistantError("No paid parking areas found in the RDW data")
            await self._store.async_save(cache)
            self.zones = ParkingZones(cache)
            self.last_error = None
            return len(self.zones)
        except (ClientError, TimeoutError, ValueError, KeyError) as err:
            self.last_error = f"{type(err).__name__}: {err}"
            raise HomeAssistantError(f"RDW download failed: {self.last_error}") from err
        except HomeAssistantError as err:
            self.last_error = str(err)
            raise
        finally:
            self._busy = False

    async def _fetch(self, name: str) -> list[dict[str, Any]]:
        dataset, columns = DATASETS[name]
        session = async_get_clientsession(self.hass)
        rows: list[dict[str, Any]] = []
        while True:
            async with session.get(
                f"{BASE_URL}/{dataset}.json",
                params={
                    "$select": columns,
                    "$order": ":id",
                    "$limit": str(PAGE),
                    "$offset": str(len(rows)),
                },
                timeout=ClientTimeout(total=180),
            ) as response:
                response.raise_for_status()
                page = await response.json()
            rows += page
            if len(page) < PAGE:
                return rows
