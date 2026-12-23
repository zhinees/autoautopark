"""Parking detection engine.

Pure Python: no Home Assistant imports, no I/O and no clock. The caller passes the
current time (epoch seconds) into every method and carries out the returned effects.
That keeps every decision explainable and lets the tests replay whole trips.

Scores are heuristic points, not probabilities.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from enum import StrEnum
import math
from typing import Any, Protocol
import uuid


class State(StrEnum):
    """Where the car is in its trip, as far as the signals tell."""

    IDLE = "idle"
    DRIVING = "driving"
    POSSIBLE_PARKING = "possible_parking"
    PARKED = "parked"
    PARKING_SUSPECTED_ACTIVE = "parking_suspected_active"
    POSSIBLE_DEPARTURE = "possible_departure"
    DEPARTED = "departed"
    UNKNOWN = "unknown"


class Signal(StrEnum):
    """Events that a phone or a car can report."""

    DRIVING_FOCUS_ON = "driving_focus_on"
    DRIVING_FOCUS_OFF = "driving_focus_off"
    BLUETOOTH_CONNECTED = "vehicle_bluetooth_connected"
    BLUETOOTH_DISCONNECTED = "vehicle_bluetooth_disconnected"
    CARPLAY_CONNECTED = "carplay_connected"
    CARPLAY_DISCONNECTED = "carplay_disconnected"
    GEAR_DRIVE = "vehicle_gear_drive"
    GEAR_PARK = "vehicle_gear_park"
    PARKING_APP_OPENED = "parking_app_opened"


class SessionStatus(StrEnum):
    """What is known about the paid parking session."""

    UNKNOWN = "unknown"
    SUSPECTED = "suspected"
    USER_CONFIRMED = "user_confirmed"
    # Reserved for a provider with an official API. Nothing sets this today.
    PROVIDER_CONFIRMED = "provider_confirmed"
    DECLINED = "declined"
    ENDED = "ended"


class Action(StrEnum):
    """Answers that the user can give."""

    START_OPEN = "START_OPEN"
    START_DECLINE = "START_DECLINE"
    START_NEVER = "START_NEVER"
    START_DONE = "START_DONE"
    START_MUTE = "START_MUTE"
    STOP_OPEN = "STOP_OPEN"
    STOP_DONE = "STOP_DONE"
    STOP_LATER = "STOP_LATER"


class Paid(StrEnum):
    """Verdict of the optional parking zone module."""

    PAID = "paid"
    FREE_NOW = "free_now"
    NOT_IN_ZONE = "not_in_zone"
    UNKNOWN = "unknown"


LIVE = {
    SessionStatus.SUSPECTED,
    SessionStatus.USER_CONFIRMED,
    SessionStatus.PROVIDER_CONFIRMED,
}

# signal -> (source, on)
_DRIVE_SIGNALS: dict[Signal, tuple[str, bool]] = {
    Signal.DRIVING_FOCUS_ON: ("focus", True),
    Signal.DRIVING_FOCUS_OFF: ("focus", False),
    Signal.BLUETOOTH_CONNECTED: ("bluetooth", True),
    Signal.BLUETOOTH_DISCONNECTED: ("bluetooth", False),
    Signal.CARPLAY_CONNECTED: ("carplay", True),
    Signal.CARPLAY_DISCONNECTED: ("carplay", False),
    Signal.GEAR_DRIVE: ("gear", True),
    Signal.GEAR_PARK: ("gear", False),
}


@dataclass
class Settings:
    """Tunable thresholds. Times in seconds, distances in metres."""

    parking_confirm_s: int = 90
    location_wait_s: int = 45
    parking_threshold: int = 60
    departure_threshold: int = 70
    departure_checks_s: tuple[int, ...] = (60, 180, 420)
    unverified_departure_s: int = 600
    departure_distance_m: int = 150
    same_spot_m: int = 100
    same_spot_s: int = 900
    max_accuracy_m: int = 200
    moving_speed_ms: float = 5.0
    start_cooldown_s: int = 300
    app_opened_window_s: int = 900
    remind_later_s: int = 600
    start_repeat_s: int = 600
    start_repeats: int = 3
    paid_check_s: int = 1800
    session_max_s: int = 24 * 3600
    live_session_max_s: int = 72 * 3600
    closing_max_s: int = 4 * 3600
    driving_stale_s: int = 12 * 3600
    restart_grace_s: int = 1800
    remind_when_location_unknown: bool = True
    remind_stop_unanswered: bool = False
    stop_when_stationary: bool = False
    zone_filter: str = "off"  # off | paid_hours | paid_zones


@dataclass
class Location:
    """One position fix."""

    latitude: float
    longitude: float
    accuracy: float | None
    at: float
    speed: float | None = None

    def distance(self, other: Location) -> float:
        """Great-circle distance in metres."""
        return distance_m(self.latitude, self.longitude, other.latitude, other.longitude)


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371000 * math.asin(math.sqrt(a))


@dataclass
class Session:
    """A (possible) paid parking session. Never proof of a real transaction."""

    id: str
    user: str
    vehicle: str
    provider: str
    started_at: float
    status: SessionStatus = SessionStatus.UNKNOWN
    location: Location | None = None
    zone: str | None = None
    reasons: list[str] = field(default_factory=list)
    last_notification_at: float | None = None
    start_reminders: int = 0
    stop_reminders: int = 0


# --- Effects -----------------------------------------------------------------


@dataclass(frozen=True)
class Notify:
    """Send a reminder. kind is start, stop or never_failed."""

    kind: str
    session_id: str


@dataclass(frozen=True)
class ClearNotification:
    """Remove a reminder that no longer applies."""

    kind: str


@dataclass(frozen=True)
class RequestLocation:
    """Ask the phone for one position fix."""


@dataclass(frozen=True)
class AddExclusion:
    """Never ask here again."""

    latitude: float
    longitude: float


Effect = Notify | ClearNotification | RequestLocation | AddExclusion


class Environment(Protocol):
    """What the engine may ask about the outside world."""

    def excluded(self, location: Location | None) -> str | None:
        """Return why this place is excluded, or None.

        With no usable location, fall back on the last known zone.
        """

    def paid(self, location: Location, now: float) -> tuple[Paid, str | None]:
        """Return the parking zone verdict and, if known, the zone id."""

    def vehicle_locked(self) -> bool | None:
        """Return the lock state, or None if unknown."""

    def end_of_day(self, now: float) -> float:
        """Return the next local midnight."""


@dataclass
class Memory:
    """Everything that has to survive a restart."""

    state: State = State.UNKNOWN
    prior: State | None = None
    # source -> [on, changed_at, has ever reported off]
    sources: dict[str, list[Any]] = field(default_factory=dict)
    drive_started_at: float | None = None
    candidate_at: float | None = None
    departure_at: float | None = None
    location_requested: bool = False
    checks_done: int = 0
    parked_location: Location | None = None
    parked_at: float | None = None
    parked_state: State | None = None
    app_opened_at: float | None = None
    ignore_app_until: float = 0
    muted_until: float = 0
    last_start_at: float | None = None
    last_start_location: Location | None = None
    session: Session | None = None
    closing: Session | None = None
    zone_verdict: str | None = None
    timers: dict[str, float] = field(default_factory=dict)
    score: int = 0
    threshold: int = 0
    evidence: list[str] = field(default_factory=list)
    reason: str = "no signals yet"

    def to_dict(self) -> dict[str, Any]:
        """Serialise for storage."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Memory:
        """Restore, ignoring fields from other versions."""
        known = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in data.items() if k in known}
        for key in ("parked_location", "last_start_location"):
            if kwargs.get(key):
                kwargs[key] = Location(**kwargs[key])
        for key in ("session", "closing"):
            if raw := kwargs.get(key):
                raw = dict(raw)
                raw["status"] = SessionStatus(raw["status"])
                if raw.get("location"):
                    raw["location"] = Location(**raw["location"])
                kwargs[key] = Session(**raw)
        kwargs["state"] = State(kwargs.get("state", State.UNKNOWN))
        for key in ("prior", "parked_state"):
            if kwargs.get(key):
                kwargs[key] = State(kwargs[key])
        return cls(**kwargs)


class Engine:
    """State machine for one driver with one vehicle."""

    def __init__(
        self,
        settings: Settings,
        env: Environment,
        *,
        user: str = "driver",
        vehicle: str = "vehicle",
        provider: str = "Q-Park",
        memory: Memory | None = None,
    ) -> None:
        """Initialise."""
        self.cfg = settings
        self.env = env
        self.user = user
        self.vehicle = vehicle
        self.provider = provider
        self.m = memory or Memory()
        self.location: Location | None = None
        self._out: list[Effect] = []

    # --- Public API ------------------------------------------------------------

    @property
    def next_timer(self) -> float | None:
        """When on_time() has to be called next."""
        return min(self.m.timers.values(), default=None)

    def on_signal(self, signal: Signal, now: float) -> list[Effect]:
        """Handle a phone or car event. Safe to call twice with the same event."""
        self._out = []
        if signal is Signal.PARKING_APP_OPENED:
            self._app_opened(now)
            return self._out
        source, on = _DRIVE_SIGNALS[signal]
        previous = self.m.sources.get(source)
        off_seen = bool(previous and previous[2]) or not on
        self.m.sources[source] = [on, now, off_seen]
        if on:
            self._drive_on(source, now)
        else:
            self._drive_off(source, now)
        return self._out

    def on_location(self, location: Location, now: float) -> list[Effect]:
        """Handle a position fix. Only used while a decision is pending."""
        self._out = []
        self.location = location
        if self.m.state is State.POSSIBLE_PARKING and self.m.location_requested:
            self._confirm_parking(now)
        elif self.m.state is State.POSSIBLE_DEPARTURE:
            self._confirm_departure(now)
        return self._out

    def on_time(self, now: float) -> list[Effect]:
        """Run every timer that is due."""
        self._out = []
        for name, due in sorted(self.m.timers.items(), key=lambda item: item[1]):
            if due <= now and self.m.timers.get(name) == due:
                del self.m.timers[name]
                getattr(self, f"_timer_{name}")(now)
        return self._out

    def on_restart(self, now: float) -> list[Effect]:
        """Settle what became due while Home Assistant was down."""
        self._out = []
        m = self.m
        due = m.timers.get("parking")
        if due is not None and now - due > self.cfg.restart_grace_s:
            # The phone has long left the car: a position now says nothing.
            del m.timers["parking"]
            self._go(State.UNKNOWN, "parking check was missed during a long outage")
        return self._out

    def on_action(self, action: Action, session_id: str, now: float) -> list[Effect]:
        """Handle a tapped notification button. Stale or unknown ids are ignored."""
        self._out = []
        m = self.m
        if action in (Action.STOP_OPEN, Action.STOP_DONE, Action.STOP_LATER):
            if m.closing is None or m.closing.id != session_id:
                return self._out
            if action is Action.STOP_LATER:
                m.timers["stop_repeat"] = now + self.cfg.remind_later_s
                m.reason = "asked to be reminded later"
            else:
                done = action is Action.STOP_DONE
                # The button itself opens the app; that is not a new parking session.
                m.ignore_app_until = now + 120
                self._close(SessionStatus.ENDED if done else SessionStatus.UNKNOWN)
                m.reason = (
                    "user says parking was stopped"
                    if done
                    else "parking app opened to stop; the result is unknown"
                )
            return self._out

        if m.session is None or m.session.id != session_id:
            return self._out
        if action is Action.START_OPEN:
            self._mark_started(SessionStatus.SUSPECTED, "parking app opened", now)
        elif action is Action.START_DONE:
            self._mark_started(
                SessionStatus.USER_CONFIRMED, "user already started parking", now
            )
        else:
            if action is Action.START_MUTE:
                m.muted_until = self.env.end_of_day(now)
            if action is Action.START_NEVER:
                if m.session.location:
                    self._out.append(
                        AddExclusion(
                            m.session.location.latitude, m.session.location.longitude
                        )
                    )
                else:
                    self._out.append(Notify("never_failed", session_id))
            self._not_paying("user says no parking session is needed")
        return self._out

    def unmute(self) -> list[Effect]:
        """Ask again today after all."""
        self.m.muted_until = 0
        self.m.reason = "questions are on again"
        return []

    def confirm_started(self, now: float) -> list[Effect]:
        """User confirms that paid parking runs."""
        self._out = []
        m = self.m
        if m.session is None:
            if m.state in (State.DRIVING, State.DEPARTED, State.POSSIBLE_PARKING):
                m.app_opened_at = now
                m.reason = "user started parking before the car was seen as parked"
                return self._out
            self._new_session(m.parked_location, now, ["user confirmed"])
        self._mark_started(SessionStatus.USER_CONFIRMED, "user confirmed the start", now)
        return self._out

    def confirm_stopped(self, now: float) -> list[Effect]:
        """User confirms that paid parking has stopped."""
        self._out = []
        if self.m.closing:
            self._close(SessionStatus.ENDED)
        elif self.m.session:
            self._not_paying("user confirmed the stop", SessionStatus.ENDED)
        return self._out

    # --- Signals -----------------------------------------------------------------

    def _drive_on(self, source: str, now: float) -> None:
        m = self.m
        m.timers["driving_stale"] = now + self.cfg.driving_stale_s
        if m.state in (State.DRIVING, State.DEPARTED):
            return
        if m.state is State.POSSIBLE_DEPARTURE:
            self._confirm_departure(now)
            return
        if m.state is State.POSSIBLE_PARKING:
            m.timers.pop("parking", None)
            m.location_requested = False
            if m.prior is None:
                self._go(State.DRIVING, f"{source} back on: short stop")
                return
        if m.session and (
            m.session.status in LIVE
            or (
                # Never answered: still worth one reminder where parking is known
                # to be paid.
                m.session.status is SessionStatus.UNKNOWN
                and (
                    self.cfg.remind_stop_unanswered
                    or (m.zone_verdict == Paid.PAID and m.session.start_reminders > 0)
                )
            )
        ):
            self._watch_departure(source, now)
            return
        m.drive_started_at = now
        m.prior = None
        self._go(State.DRIVING, f"{source} on")

    def _drive_off(self, source: str, now: float) -> None:
        m = self.m
        if m.state in (
            State.PARKED,
            State.PARKING_SUSPECTED_ACTIVE,
            State.POSSIBLE_PARKING,
        ):
            return
        m.timers.pop("driving_stale", None)
        for i in ("departure", "departure_final"):
            m.timers.pop(i, None)
        if m.state is not State.POSSIBLE_DEPARTURE:
            m.prior = None
        if m.closing and m.closing.stop_reminders < 2 and "stop_repeat" not in m.timers:
            # Not answered during the drive: one follow-up now that it is safe.
            self._remind_stop(now)
        m.candidate_at = now
        m.location_requested = False
        m.timers["parking"] = now + self.cfg.parking_confirm_s
        self._go(State.POSSIBLE_PARKING, f"{source} off")

    def _app_opened(self, now: float) -> None:
        m = self.m
        if now < m.ignore_app_until:
            return
        if m.session and m.state in (State.PARKED, State.PARKING_SUSPECTED_ACTIVE):
            if m.session.status not in LIVE:
                self._mark_started(SessionStatus.SUSPECTED, "parking app opened", now)
        elif m.state is State.PARKED:
            self._new_session(m.parked_location, now, ["parking app opened"])
            self._mark_started(SessionStatus.SUSPECTED, "parking app opened", now)
        elif m.state is not State.POSSIBLE_DEPARTURE and m.closing is None:
            # People often start parking while still in the car.
            m.app_opened_at = now

    # --- Parking ---------------------------------------------------------------

    def _timer_parking(self, now: float) -> None:
        self._confirm_parking(now)

    def _confirm_parking(self, now: float) -> None:
        m, cfg = self.m, self.cfg
        location = self._usable_location(since=(m.candidate_at or now) - 5)
        if location is None and not m.location_requested:
            m.location_requested = True
            m.timers["parking"] = now + cfg.location_wait_s
            self._out.append(RequestLocation())
            return
        if location is None and now < m.timers.get("parking", 0):
            return  # An unusable fix came in; keep waiting for a better one.
        m.timers.pop("parking", None)
        m.location_requested = False

        points = [(20, "stayed stopped")]
        for source, (on, changed_at, off_seen) in m.sources.items():
            if not on:
                if changed_at < (m.candidate_at or now) - 600:
                    continue  # Left over from an earlier trip.
                points.append((40, f"{source} off"))
            elif off_seen:
                # Only trust "still on" from a source known to report "off" too.
                points.append((-60, f"{source} still on"))
        if self.env.vehicle_locked():
            points.append((20, "vehicle locked"))
        if location and (location.speed or 0) > cfg.moving_speed_ms:
            points.append((-80, "still moving"))
        if not self._score(points, cfg.parking_threshold):
            if any(on for on, _, _ in m.sources.values()) or (
                location and (location.speed or 0) > cfg.moving_speed_ms
            ):
                m.prior = None
                m.timers["driving_stale"] = now + cfg.driving_stale_s
                self._go(State.DRIVING, "not enough evidence of parking")
            else:
                self._go(State.UNKNOWN, "not enough evidence of parking")
            return

        if self._same_spot(location, now):
            restored = m.parked_state or State.PARKED
            m.prior = None
            self._go(restored, "back at the same spot: nothing to ask")
            if m.app_opened_at and m.session and m.session.status not in LIVE:
                self._mark_started(SessionStatus.SUSPECTED, "parking app opened", now)
            m.app_opened_at = None
            return
        if m.session:
            if m.prior is not None:
                self._depart(now, "parked again elsewhere", drive_on=False)
            m.session = None
        m.prior = None
        self._parked(location, now)

    def _same_spot(self, location: Location | None, now: float) -> bool:
        m, cfg = self.m, self.cfg
        if m.parked_at is None or m.parked_state is None:
            return False
        if m.session is None:
            # Nothing was asked last time (home, or free at that hour): look again.
            return False
        started = m.departure_at if m.prior else m.drive_started_at
        drive = now - (started or now)
        if location and m.parked_location:
            slack = min(location.accuracy or 50, 100)
            near = location.distance(m.parked_location) <= cfg.same_spot_m + slack
            # While departure was being watched, "near" alone is enough: the driver
            # sat in the car. Otherwise a long trip that ends here is a new visit.
            return near and (m.prior is not None or drive <= cfg.same_spot_s)
        # Without positions, only a very short "drive" counts as not having left.
        return started is not None and drive <= 300 + cfg.parking_confirm_s

    def _parked(self, location: Location | None, now: float) -> None:
        m, cfg = self.m, self.cfg
        m.parked_location, m.parked_at = location, now
        opened = m.app_opened_at
        m.app_opened_at = None
        m.zone_verdict = None
        app_opened = opened is not None and now - opened <= cfg.app_opened_window_s
        reasons = list(m.evidence)
        m.timers["session_expiry"] = now + cfg.session_max_s

        if not app_opened and (why := self.env.excluded(location)):
            self._go(State.PARKED, f"excluded place: {why}")
            return
        verdict, zone = self.env.paid(location, now) if location else (Paid.UNKNOWN, None)
        m.zone_verdict = verdict.value
        if not app_opened and (
            (verdict is Paid.FREE_NOW and cfg.zone_filter != "off")
            or (verdict is Paid.NOT_IN_ZONE and cfg.zone_filter == "paid_zones")
        ):
            self._go(State.PARKED, f"zone data says {verdict}")
            if verdict is Paid.FREE_NOW:
                m.timers["paid_check"] = now + cfg.paid_check_s
                m.timers["session_expiry"] = now + cfg.live_session_max_s
            return

        self._new_session(location, now, [*reasons, f"zone: {verdict}"], zone)
        if app_opened:
            self._go(State.PARKED, "parked")
            self._mark_started(
                SessionStatus.SUSPECTED, "parking app was opened on arrival", now
            )
            return
        if location is None and not cfg.remind_when_location_unknown:
            self._go(State.PARKED, "location unknown: reminder is turned off for this")
            return
        if self._recently_asked(location, now):
            self._go(State.PARKED, "already asked here moments ago")
            return
        if now < m.muted_until:
            self._go(State.PARKED, "questions are off for today")
            return
        m.last_start_at, m.last_start_location = now, location
        self._ask_start(now)
        self._go(
            State.PARKED,
            "parked: asked about parking" + ("" if location else " (location unknown)"),
        )

    def _ask_start(self, now: float) -> None:
        m, cfg = self.m, self.cfg
        assert m.session
        m.session.start_reminders += 1
        m.session.last_notification_at = now
        self._out.append(Notify("start", m.session.id))
        if m.session.start_reminders <= cfg.start_repeats:
            m.timers["start_repeat"] = now + cfg.start_repeat_s

    def _timer_start_repeat(self, now: float) -> None:
        """Ask again, but only while the car still stands there unanswered."""
        m = self.m
        if (
            m.state is not State.PARKED
            or m.session is None
            or m.session.status is not SessionStatus.UNKNOWN
            or m.session.start_reminders == 0
        ):
            return
        if m.session.location and self.cfg.zone_filter != "off":
            verdict, _ = self.env.paid(m.session.location, now)
            m.zone_verdict = verdict.value
            if verdict is Paid.FREE_NOW:
                m.reason = "paid hours are over: stopped asking"
                m.timers["paid_check"] = now + self.cfg.paid_check_s
                return
        self._ask_start(now)

    def _timer_paid_check(self, now: float) -> None:
        """Parked for free: ask when paid hours are about to start. Uses no phone."""
        m = self.m
        if (
            m.state is not State.PARKED
            or m.parked_location is None
            or (m.session and m.session.status is not SessionStatus.UNKNOWN)
        ):
            return
        verdict, zone = self.env.paid(m.parked_location, now)
        m.zone_verdict = verdict.value
        if verdict is not Paid.PAID or now < m.muted_until:
            m.timers["paid_check"] = now + self.cfg.paid_check_s
            return
        expiry = m.timers.get("session_expiry")
        self._new_session(m.parked_location, now, ["paid hours are starting"], zone)
        if expiry:
            m.timers["session_expiry"] = expiry
        self._go(State.PARKED, "paid hours are starting: asked about parking")
        self._ask_start(now)

    def _recently_asked(self, location: Location | None, now: float) -> bool:
        m = self.m
        if m.last_start_at is None or now - m.last_start_at > self.cfg.start_cooldown_s:
            return False
        if location is None or m.last_start_location is None:
            return True
        return location.distance(m.last_start_location) <= 2 * self.cfg.same_spot_m

    # --- Departure ---------------------------------------------------------------

    def _watch_departure(self, source: str, now: float) -> None:
        m, cfg = self.m, self.cfg
        if m.state is not State.POSSIBLE_PARKING:
            m.prior = m.state
            m.departure_at = now
        m.checks_done = 0
        m.timers["departure"] = now + cfg.departure_checks_s[0]
        m.timers["departure_final"] = now + cfg.unverified_departure_s
        self._go(State.POSSIBLE_DEPARTURE, f"{source} on while parking may be running")
        self._confirm_departure(now)

    def _timer_departure(self, now: float) -> None:
        m, cfg = self.m, self.cfg
        if m.state is not State.POSSIBLE_DEPARTURE:
            return
        self._confirm_departure(now)
        if m.state is not State.POSSIBLE_DEPARTURE:
            return
        m.checks_done += 1
        if self.location is None or now - self.location.at > 45:
            self._out.append(RequestLocation())
        if m.checks_done < len(cfg.departure_checks_s):
            m.timers["departure"] = (m.departure_at or now) + cfg.departure_checks_s[
                m.checks_done
            ]
            m.timers["departure"] = max(m.timers["departure"], now + 30)

    def _timer_departure_final(self, now: float) -> None:
        if self.m.state is State.POSSIBLE_DEPARTURE:
            self._confirm_departure(now, final=True)

    def _confirm_departure(self, now: float, final: bool = False) -> None:
        m, cfg = self.m, self.cfg
        points: list[tuple[int, str]] = []
        for source, (on, _, _) in m.sources.items():
            if on:
                points.append((30, f"{source} on"))
        # Several phone signals describe the same thing: count them once.
        points = points[:1] if points else []
        if (gear := m.sources.get("gear")) and gear[0]:
            points.append((40, "gear in drive"))
        location = self._usable_location(since=m.departure_at or now)
        if location:
            if m.parked_location:
                moved = location.distance(m.parked_location) - (location.accuracy or 50)
                if moved > cfg.departure_distance_m:
                    points.append((50, "moved away from the parking spot"))
            if (location.speed or 0) > cfg.moving_speed_ms:
                points.append((40, "moving"))
        if final and (
            location is None or m.parked_location is None or now - location.at > 240
        ):
            points.append((40, "no position to check, but the drive signal stayed on"))
        if self._score(points, cfg.departure_threshold):
            self._depart(now, "drove away")

    def _depart(self, now: float, reason: str, drive_on: bool = True) -> None:
        m = self.m
        for name in ("departure", "departure_final", "session_expiry"):
            m.timers.pop(name, None)
        m.closing, m.session = m.session, None
        m.parked_location = m.parked_at = m.parked_state = None
        m.prior = m.zone_verdict = None
        m.drive_started_at = m.departure_at
        m.timers["closing_expiry"] = now + self.cfg.closing_max_s
        self._out.append(ClearNotification("start"))
        if drive_on:
            self._go(State.DEPARTED, reason)
        if drive_on and self.cfg.stop_when_stationary:
            return
        self._remind_stop(now)

    def _remind_stop(self, now: float) -> None:
        if closing := self.m.closing:
            closing.stop_reminders += 1
            closing.last_notification_at = now
            self._out.append(Notify("stop", closing.id))

    def _timer_stop_repeat(self, now: float) -> None:
        self._remind_stop(now)

    # --- Sessions ----------------------------------------------------------------

    def _new_session(
        self,
        location: Location | None,
        now: float,
        reasons: list[str],
        zone: str | None = None,
    ) -> None:
        self.m.session = Session(
            id=uuid.uuid4().hex[:12],
            user=self.user,
            vehicle=self.vehicle,
            provider=self.provider,
            started_at=now,
            location=location,
            zone=zone,
            reasons=reasons,
        )
        self.m.timers["session_expiry"] = now + self.cfg.session_max_s

    def _mark_started(self, status: SessionStatus, reason: str, now: float) -> None:
        m = self.m
        assert m.session
        if m.session.status is not SessionStatus.USER_CONFIRMED:
            m.session.status = status
        m.session.reasons.append(reason)
        m.timers["session_expiry"] = m.session.started_at + self.cfg.live_session_max_s
        self._out.append(ClearNotification("start"))
        m.parked_state = State.PARKING_SUSPECTED_ACTIVE
        if m.state is State.DRIVING:
            # Answered late, already back on the road: check for departure now.
            m.departure_at = m.drive_started_at or now
            m.prior = State.PARKING_SUSPECTED_ACTIVE
            m.checks_done = 0
            m.timers["departure"] = now + 1
            m.timers["departure_final"] = now + self.cfg.unverified_departure_s
            self._go(State.POSSIBLE_DEPARTURE, f"{reason} after driving off")
        elif m.state in (State.POSSIBLE_DEPARTURE, State.POSSIBLE_PARKING):
            m.prior = State.PARKING_SUSPECTED_ACTIVE
            m.departure_at = m.departure_at or m.drive_started_at or now
        else:
            self._go(State.PARKING_SUSPECTED_ACTIVE, reason)

    def _not_paying(
        self, reason: str, status: SessionStatus = SessionStatus.DECLINED
    ) -> None:
        m = self.m
        assert m.session
        m.session.status = status
        self._out.append(ClearNotification("start"))
        m.parked_state = State.PARKED
        if m.state is State.PARKING_SUSPECTED_ACTIVE:
            self._go(State.PARKED, reason)
        elif m.state is State.POSSIBLE_DEPARTURE:
            for name in ("departure", "departure_final"):
                m.timers.pop(name, None)
            m.prior = None
            m.drive_started_at = m.departure_at
            self._go(State.DRIVING, reason)
        else:
            m.reason = reason

    def _close(self, status: SessionStatus) -> None:
        m = self.m
        assert m.closing
        m.closing.status = status
        m.closing = None
        for name in ("closing_expiry", "stop_repeat"):
            m.timers.pop(name, None)
        self._out.append(ClearNotification("stop"))
        if m.state is State.DEPARTED:
            self._go(State.DRIVING, "stop reminder answered")

    def _timer_closing_expiry(self, now: float) -> None:
        if self.m.closing:
            self._close(SessionStatus.UNKNOWN)

    def _timer_session_expiry(self, now: float) -> None:
        """Forget coordinates and the session once they are too old to matter."""
        m = self.m
        m.session = None
        m.parked_location = m.parked_at = m.parked_state = None
        m.last_start_at = m.last_start_location = m.zone_verdict = None
        self.location = None
        self._out.append(ClearNotification("start"))
        if m.state in (
            State.PARKED,
            State.PARKING_SUSPECTED_ACTIVE,
            State.POSSIBLE_DEPARTURE,
        ):
            for name in ("departure", "departure_final"):
                m.timers.pop(name, None)
            m.prior = None
            self._go(State.IDLE, "session expired and its location was deleted")

    def _timer_driving_stale(self, now: float) -> None:
        if self.m.state in (State.DRIVING, State.DEPARTED):
            for source in self.m.sources.values():
                source[0] = False
            self._go(State.UNKNOWN, "no signals for a long time")

    # --- Helpers -----------------------------------------------------------------

    def _usable_location(self, since: float) -> Location | None:
        loc = self.location
        if loc is None or loc.at < since:
            return None
        if (loc.accuracy or 0) > self.cfg.max_accuracy_m:
            return None
        return loc

    def _score(self, points: list[tuple[int, str]], threshold: int) -> bool:
        self.m.score = sum(p for p, _ in points)
        self.m.threshold = threshold
        self.m.evidence = [f"{p:+d} {why}" for p, why in points]
        return self.m.score >= threshold

    def _go(self, state: State, reason: str) -> None:
        self.m.state = state
        self.m.reason = reason
        if state in (State.PARKED, State.PARKING_SUSPECTED_ACTIVE):
            self.m.parked_state = state
