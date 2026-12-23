"""A practice trip: real notifications on the phone for a drive that never happens.

It runs a second engine with invented positions. The location of the phone, the stored
parking state and the rest of Home Assistant are left alone. Nothing is saved.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later

from . import engine as eng

ARRIVE_S = 10
LEAVE_S = 60
LATER_S = 60
MAX_S = 1800
# Tapping "Open" starts the parking app, which signals that it was opened.
AFTERCARE_S = 120
# Any two places about a kilometre apart will do.
PARKED_AT = (52.3731, 4.8926)
AWAY_AT = (52.3821, 4.8926)


class _PaidStreet:
    """Environment in which every place is paid and nothing is excluded."""

    def excluded(self, location: eng.Location | None) -> str | None:
        return None

    def paid(self, location: eng.Location, now: float) -> tuple[eng.Paid, str | None]:
        return eng.Paid.PAID, None

    def vehicle_locked(self) -> bool | None:
        return None

    def end_of_day(self, now: float) -> float:
        return now


class PracticeTrip:
    """Parks after a few seconds and drives off a minute after the answer."""

    def __init__(
        self,
        hass: HomeAssistant,
        now: Callable[[], float],
        send: Callable[[list[eng.Effect]], Awaitable[None]],
    ) -> None:
        """Initialise. send carries out reminders and clears."""
        self._hass = hass
        self._now = now
        self._send = send
        self._unsub: CALLBACK_TYPE | None = None
        self._ends_at = 0.0
        self.running = False
        self.engine = self._new_engine()

    @staticmethod
    def _new_engine() -> eng.Engine:
        settings = eng.Settings(
            parking_confirm_s=ARRIVE_S, start_repeats=0, remind_later_s=LATER_S
        )
        return eng.Engine(settings, _PaidStreet())

    @property
    def active(self) -> bool:
        """Whether signals from the parking app may still belong to the practice."""
        return self.running or self._now() < self._ends_at + AFTERCARE_S

    def _place(self, where: tuple[float, float], now: float) -> None:
        self.engine.on_location(eng.Location(*where, 10, now), now)

    async def async_start(self) -> None:
        """Pretend to stop the car."""
        self._cancel()
        now = self._now()
        self.engine = self._new_engine()
        self.running = True
        self._ends_at = now + MAX_S
        self.engine.on_signal(eng.Signal.DRIVING_FOCUS_ON, now)
        self.engine.on_signal(eng.Signal.DRIVING_FOCUS_OFF, now)
        self._later(ARRIVE_S, self._arrive)

    async def _arrive(self, _: datetime) -> None:
        now = self._now()
        self._place(PARKED_AT, now)
        await self._run(self.engine.on_time(now))

    async def _leave(self, _: datetime) -> None:
        now = self._now()
        self._place(AWAY_AT, now)
        await self._run(self.engine.on_signal(eng.Signal.DRIVING_FOCUS_ON, now))

    async def _remind_again(self, _: datetime) -> None:
        await self._run(self.engine.on_time(self._now()))

    async def _expire(self, _: datetime) -> None:
        self._finish()
        await self._send([eng.ClearNotification("start"), eng.ClearNotification("stop")])

    async def async_action(self, action: eng.Action, session_id: str) -> bool:
        """Handle a tapped button. Returns False when it is not from the practice."""
        m = self.engine.m
        if not self.running or session_id not in {
            s.id for s in (m.session, m.closing) if s
        }:
            return False
        await self._run(self.engine.on_action(action, session_id, self._now()))
        return True

    async def async_app_opened(self) -> None:
        """Take opening the parking app as the answer to the question."""
        session = self.engine.m.session
        if self.running and session and session.status is eng.SessionStatus.UNKNOWN:
            signal = eng.Signal.PARKING_APP_OPENED
            await self._run(self.engine.on_signal(signal, self._now()))

    async def _run(self, effects: list[eng.Effect]) -> None:
        m = self.engine.m
        if m.session and m.session.status in eng.LIVE:
            self._later(LEAVE_S, self._leave)
        elif "stop_repeat" in m.timers:
            self._later(LATER_S, self._remind_again)
        elif m.closing or (m.session and m.session.status is eng.SessionStatus.UNKNOWN):
            self._later(max(self._ends_at - self._now(), 1), self._expire)
        else:
            self._finish()
        await self._send(
            [e for e in effects if isinstance(e, eng.Notify | eng.ClearNotification)]
        )

    @callback
    def _finish(self) -> None:
        self._cancel()
        self.running = False
        self._ends_at = self._now()

    @callback
    def _later(self, seconds: float, step: Callable[[datetime], Awaitable[None]]) -> None:
        self._cancel()
        self._unsub = async_call_later(self._hass, seconds, step)

    @callback
    def _cancel(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None

    @callback
    def async_stop(self) -> None:
        """Forget the practice when the integration unloads."""
        self._cancel()
        self.running = False
