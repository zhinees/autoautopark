"""Connects the engine to Home Assistant for one driver and vehicle."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
import logging
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_LATITUDE, ATTR_LONGITUDE, STATE_HOME
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import engine as eng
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
    provider_url,
)
from .messages import TEXTS, TITLE
from .practice import PracticeTrip
from .zone_store import ZoneStore

_LOGGER = logging.getLogger(__name__)

ACTION_PREFIX = "AUTOAUTOPARK_"
EXCLUSION_RADIUS_M = 150
URGENT = {
    "push": {"interruption-level": "time-sensitive"},
    "ttl": 0,
    "priority": "high",
}
# The Driving Focus of iOS holds back time-sensitive notifications, and it is on when the
# stop reminder is sent. Only critical alerts pass. They also ignore the silent switch,
# hence the lower volume.
CRITICAL = {
    **URGENT,
    "push": {
        "interruption-level": "critical",
        "sound": {"name": "default", "critical": 1, "volume": 0.5},
    },
}
GEAR_DRIVE = {"d", "r", "drive", "reverse"}
GEAR_PARK = {"p", "park"}
NO_STATE = {"unavailable", "unknown", ""}
AMSTERDAM = ZoneInfo("Europe/Amsterdam")
# Options that map one to one onto engine settings.
SETTING_KEYS = (
    "parking_confirm_s",
    "parking_threshold",
    "departure_threshold",
    "departure_distance_m",
    "remind_later_s",
    "start_repeat_s",
    "start_repeats",
    "remind_when_location_unknown",
    "remind_stop_unanswered",
    "stop_when_stationary",
    CONF_ZONE_FILTER,
)

type AutoAutoParkEntry = ConfigEntry[Manager]


def _now() -> float:
    return dt_util.utcnow().timestamp()


class Manager:
    """Runs the engine, and is the engine's Environment."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, zones: ZoneStore) -> None:
        """Initialise."""
        self.hass = hass
        self.entry = entry
        self.conf: dict[str, Any] = {**entry.data, **entry.options}
        self.exclusions: list[dict[str, Any]] = []
        self.last_error: str | None = None
        self.log: deque[dict[str, Any]] = deque(maxlen=50)
        self.zone_store = zones
        self._shown: set[str] = set()
        self._store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True
        )
        self._listeners: list[Callable[[], None]] = []
        self._unsub: list[CALLBACK_TYPE] = []
        self._unsub_timer: CALLBACK_TYPE | None = None
        self.engine = self._make_engine(None)
        self.practice = PracticeTrip(hass, _now, self._practice_effects)

    def _make_engine(self, memory: eng.Memory | None) -> eng.Engine:
        settings = eng.Settings(
            **{
                k: int(v) if type(v) is float else v
                for k in SETTING_KEYS
                if (v := self.conf.get(k)) is not None
            }
        )
        return eng.Engine(
            settings,
            self,
            user=self.conf[CONF_PERSON],
            vehicle=self.conf[CONF_VEHICLE],
            provider=self.conf[CONF_PROVIDER],
            memory=memory,
        )

    # --- Life cycle --------------------------------------------------------------

    async def async_start(self) -> None:
        """Restore state and start listening."""
        if data := await self._store.async_load():
            self.exclusions = data.get("exclusions", [])
            self._shown = set(data.get("shown", []))
            try:
                self.engine = self._make_engine(eng.Memory.from_dict(data["memory"]))
            except KeyError, TypeError, ValueError:
                _LOGGER.warning("Stored parking state is unreadable; starting fresh")

        tracker = self.conf[CONF_TRACKER]
        self._unsub += [
            async_track_state_change_event(self.hass, tracker, self._tracker_event),
            async_track_state_report_event(self.hass, tracker, self._tracker_event),
            self.hass.bus.async_listen(
                "mobile_app_notification_action", self._action_event
            ),
        ]
        if gear := self.conf.get(CONF_GEAR):
            self._unsub.append(
                async_track_state_change_event(self.hass, gear, self._gear_event)
            )
        await self._apply("start", self.engine.on_restart(_now()))

    async def async_stop(self) -> None:
        """Stop listening and save."""
        for unsub in self._unsub:
            unsub()
        self._unsub.clear()
        self.practice.async_stop()
        if self._unsub_timer:
            self._unsub_timer()
            self._unsub_timer = None
        await self._save()

    async def async_remove_data(self) -> None:
        """Delete everything stored for this driver."""
        await self._store.async_remove()

    async def _save(self) -> None:
        await self._store.async_save(
            {
                "memory": self.engine.m.to_dict(),
                "exclusions": self.exclusions,
                "shown": sorted(self._shown),
            }
        )

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call listener after each change."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    # --- Input -------------------------------------------------------------------

    async def async_signal(self, signal: eng.Signal) -> None:
        """Handle a signal from the phone."""
        if signal is eng.Signal.PARKING_APP_OPENED and self.practice.active:
            await self.practice.async_app_opened()
            return  # Opened from a practice notification.
        await self._apply(signal.value, self.engine.on_signal(signal, _now()))

    async def async_confirm(self, started: bool) -> None:
        """Handle the confirm buttons."""
        now = _now()
        if started:
            await self._apply("confirm_started", self.engine.confirm_started(now))
        else:
            await self._apply("confirm_stopped", self.engine.confirm_stopped(now))

    async def async_unmute(self) -> None:
        """Turn questions back on for today."""
        await self._apply("unmute", self.engine.unmute())

    async def async_remove_exclusions(self, keep: list[str]) -> None:
        """Keep only the listed places on the never-ask list."""
        self.exclusions = [e for e in self.exclusions if e["id"] in keep]
        await self._save()

    async def _tracker_event(self, event: Event[Any]) -> None:
        state: State | None = event.data["new_state"]
        if "old_state" in event.data:
            old: State | None = event.data["old_state"]
            # The first state after a restart is a restored, possibly hours old one.
            if old is None or old.state == "unavailable":
                return
        if state is None or (location := self._to_location(state)) is None:
            return
        before = self.engine.m.state
        effects = self.engine.on_location(location, _now())
        if effects or self.engine.m.state is not before:
            await self._apply("location", effects)

    async def _gear_event(self, event: Event[Any]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        # A sleeping car reports "p" or nothing, so only real changes of gear count.
        if old is None or new is None or old.state.lower() in NO_STATE:
            return
        was, is_ = old.state.lower(), new.state.lower()
        if is_ in GEAR_DRIVE and was not in GEAR_DRIVE:
            await self.async_signal(eng.Signal.GEAR_DRIVE)
        elif is_ in GEAR_PARK and was not in GEAR_PARK:
            await self.async_signal(eng.Signal.GEAR_PARK)

    async def _action_event(self, event: Event[Any]) -> None:
        raw = str(event.data.get("action", ""))
        if not raw.upper().startswith(ACTION_PREFIX):
            return
        name, _, session_id = raw[len(ACTION_PREFIX) :].rpartition("_")
        try:
            action = eng.Action(name.upper())
        except ValueError:
            return
        if await self.practice.async_action(action, session_id.lower()):
            return
        m = self.engine.m
        if session_id.lower() not in {s.id for s in (m.session, m.closing) if s}:
            return  # Another driver's notification, or an old one.
        self._shown.discard(name.upper().split("_")[0].lower())
        await self._apply(
            name.lower(), self.engine.on_action(action, session_id.lower(), _now())
        )

    async def _timer(self, _: datetime) -> None:
        self._unsub_timer = None
        await self._apply("timer", self.engine.on_time(_now()))

    # --- Output --------------------------------------------------------------------

    async def _apply(self, cause: str, effects: list[eng.Effect]) -> None:
        """Save first, then act, so that a crash cannot repeat a reminder."""
        m = self.engine.m
        if self.conf.get(CONF_EVENT_LOG):
            self.log.append(
                {
                    "at": dt_util.utcnow().isoformat(timespec="seconds"),
                    "event": cause,
                    "state": m.state.value,
                    "reason": m.reason,
                    "score": m.score,
                }
            )
        for effect in effects:
            if isinstance(effect, eng.AddExclusion):
                self.exclusions.append(
                    {
                        "id": dt_util.utcnow().strftime("%Y%m%d%H%M%S%f"),
                        ATTR_LATITUDE: effect.latitude,
                        ATTR_LONGITUDE: effect.longitude,
                    }
                )
        self._schedule()
        await self._save()
        error = self.last_error
        self.update_entities()
        for effect in effects:
            match effect:
                case eng.Notify():
                    await self._send_reminder(effect)
                case eng.ClearNotification() if effect.kind in self._shown:
                    self._shown.discard(effect.kind)
                    await self._notify(
                        "clear_notification", {"tag": self._tag(effect.kind)}
                    )
                case eng.RequestLocation():
                    await self._notify("request_location_update")
        if self.last_error != error:
            self.update_entities()

    @callback
    def update_entities(self) -> None:
        """Let the entities show the current state."""
        for listener in list(self._listeners):
            listener()

    @callback
    def _schedule(self) -> None:
        if self._unsub_timer:
            self._unsub_timer()
            self._unsub_timer = None
        if (due := self.engine.next_timer) is not None:
            when = dt_util.utc_from_timestamp(max(due, _now() + 0.1))
            self._unsub_timer = async_track_point_in_utc_time(
                self.hass, self._timer, when
            )

    def _tag(self, kind: str) -> str:
        return f"autoautopark-{kind}-{self.entry.entry_id[-8:].lower()}"

    @property
    def _stop_urgency(self) -> dict[str, Any]:
        return CRITICAL if self.conf.get(CONF_STOP_CRITICAL, True) else URGENT

    async def async_practice(self) -> None:
        """Start a practice trip, unless something real is going on."""
        m = self.engine.m
        if (m.session and m.session.status in eng.LIVE) or m.closing:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="practice_while_parking"
            )
        await self.practice.async_start()

    async def _practice_effects(self, effects: list[eng.Effect]) -> None:
        for effect in effects:
            if isinstance(effect, eng.Notify):
                await self._send_reminder(effect, practice=True)
            elif isinstance(effect, eng.ClearNotification):
                tag = self._tag(f"practice-{effect.kind}")
                await self._notify("clear_notification", {"tag": tag})
        self.update_entities()

    async def _send_reminder(self, effect: eng.Notify, practice: bool = False) -> None:
        text = TEXTS[self.conf[CONF_LANGUAGE]]
        kind = effect.kind
        data: dict[str, Any] = {
            "tag": self._tag(f"practice-{kind}" if practice else kind),
            "group": "autoautopark",
            **(self._stop_urgency if kind == "stop" else URGENT),
        }
        answers = {
            "start": (
                "START_DONE",
                "START_DECLINE",
                "START_MUTE",
                "START_NEVER",
            ),
            "stop": ("STOP_DONE", "STOP_LATER"),
        }.get(kind)
        if answers:
            provider = self.conf[CONF_PROVIDER]
            url = provider_url(provider, self.conf.get(CONF_PROVIDER_URL))
            # Tapping the notification itself opens the parking app too, instead of
            # Home Assistant. That sends no answer; the app automation reports it.
            data["url"] = data["clickAction"] = url
            opener = f"{kind.upper()}_OPEN"
            data["actions"] = [
                {
                    "action": f"{ACTION_PREFIX}{opener}_{effect.session_id}",
                    "title": text["open"].format(provider=provider),
                    "uri": url,
                }
            ] + [
                {
                    "action": f"{ACTION_PREFIX}{answer}_{effect.session_id}",
                    "title": text[answer],
                }
                for answer in answers
            ]
        if practice:
            await self._notify(f"{text['practice']}: {text[kind]}", data, TITLE)
            return
        self._shown.add(kind)
        await self._notify(text[kind], data, TITLE)

    async def async_test_notification(self) -> None:
        """Send a harmless notification."""
        text = TEXTS[self.conf[CONF_LANGUAGE]]
        # Sent like the stop reminder, the one that has to pass the Driving Focus.
        data = {"tag": self._tag("test"), **self._stop_urgency}
        await self._notify(text["test"], data, TITLE)
        if self.last_error:
            raise HomeAssistantError(self.last_error)

    async def _notify(
        self, message: str, data: dict[str, Any] | None = None, title: str | None = None
    ) -> None:
        payload: dict[str, Any] = {"message": message}
        if title:
            payload["title"] = title
        if data:
            payload["data"] = data
        try:
            await self.hass.services.async_call(
                "notify", self.conf[CONF_NOTIFY], payload, blocking=True
            )
        except HomeAssistantError as err:
            self.last_error = f"notify.{self.conf[CONF_NOTIFY]} failed: {err}"
            _LOGGER.error("%s", self.last_error)
        else:
            self.last_error = None

    # --- Environment for the engine ----------------------------------------------

    @staticmethod
    def _to_location(state: State) -> eng.Location | None:
        lat, lon = (
            state.attributes.get(ATTR_LATITUDE),
            state.attributes.get(ATTR_LONGITUDE),
        )
        if lat is None or lon is None:
            return None
        return eng.Location(
            latitude=float(lat),
            longitude=float(lon),
            # The companion app integration reports 0 when it has no accuracy.
            accuracy=float(state.attributes.get("gps_accuracy") or 0) or None,
            at=state.last_reported.timestamp(),
            speed=state.attributes.get("speed"),
        )

    def excluded(self, location: eng.Location | None) -> str | None:
        """Check excluded zones and the never-ask list."""
        zones = [
            z for zid in self.conf.get(CONF_ZONES, []) if (z := self.hass.states.get(zid))
        ]
        if location is None:
            # iOS reports leaving a zone, so the last known zone is a fair fallback.
            tracker = self.hass.states.get(self.conf[CONF_TRACKER])
            if tracker is None:
                return None
            inside = tracker.attributes.get("in_zones") or []
            for zone in zones:
                if (
                    zone.entity_id in inside
                    or tracker.state == zone.name
                    or (zone.entity_id == "zone.home" and tracker.state == STATE_HOME)
                ):
                    return zone.name
            return None
        slack = min(location.accuracy or 0, 50)
        for zone in zones:
            attrs = zone.attributes
            if ATTR_LATITUDE not in attrs:
                continue
            gap = eng.distance_m(
                location.latitude,
                location.longitude,
                attrs[ATTR_LATITUDE],
                attrs[ATTR_LONGITUDE],
            )
            if gap <= attrs.get("radius", 100) + slack:
                return zone.name
        for place in self.exclusions:
            gap = eng.distance_m(
                location.latitude,
                location.longitude,
                place[ATTR_LATITUDE],
                place[ATTR_LONGITUDE],
            )
            if gap <= EXCLUSION_RADIUS_M:
                return "never ask here"
        return None

    def paid(self, location: eng.Location, now: float) -> tuple[eng.Paid, str | None]:
        """Ask the optional zone module."""
        if self.conf.get(CONF_ZONE_FILTER, "off") == "off" or not self.zone_store.zones:
            return eng.Paid.UNKNOWN, None
        return self.zone_store.zones.lookup(
            location.latitude,
            location.longitude,
            location.accuracy,
            datetime.fromtimestamp(now, AMSTERDAM),
        )

    def end_of_day(self, now: float) -> float:
        """Return the next midnight in the time zone of Home Assistant."""
        local = dt_util.as_local(dt_util.utc_from_timestamp(now))
        return dt_util.start_of_local_day(local.date() + timedelta(days=1)).timestamp()

    def vehicle_locked(self) -> bool | None:
        """Read the lock without waking the car."""
        lock = self.conf.get(CONF_LOCK)
        state = self.hass.states.get(lock) if lock else None
        if state is None or state.state not in ("locked", "unlocked"):
            return None
        return state.state == "locked"
