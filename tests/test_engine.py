"""Simulated trips. No Home Assistant, no phone and no car involved."""

import json

import pytest

from custom_components.autoautopark.engine import (
    Action,
    AddExclusion,
    Engine,
    Location,
    Memory,
    Notify,
    Paid,
    RequestLocation,
    SessionStatus,
    Settings,
    Signal,
    State,
)

T0 = 1_800_000_000.0
STREET = (52.3700, 5.2200)
FAR = (52.3900, 5.2500)
HOME = (52.3500, 5.2000)

ON, OFF = Signal.DRIVING_FOCUS_ON, Signal.DRIVING_FOCUS_OFF
BT_ON, BT_OFF = Signal.BLUETOOTH_CONNECTED, Signal.BLUETOOTH_DISCONNECTED


class World:
    """A phone, a clock and a street plan."""

    def __init__(self, memory=None, **settings):
        """Initialise."""
        self.now = T0
        self.notes: list[str] = []
        self.requests = 0
        self.answer = None  # position that the phone returns when asked
        self.accuracy = 10.0
        self.zone_verdict = Paid.UNKNOWN
        self.places = []
        self.locked = None
        self.engine = Engine(Settings(**settings), self, memory=memory)

    # Environment
    def excluded(self, location):
        if location is None:
            return None
        spots = {"home": HOME, **{f"place{i}": p for i, p in enumerate(self.places)}}
        for name, (lat, lon) in spots.items():
            if location.distance(Location(lat, lon, None, 0)) < 150:
                return name
        return None

    def paid(self, location, now):
        return self.zone_verdict, None

    def vehicle_locked(self):
        return self.locked

    def end_of_day(self, now):
        return T0 + 6 * 3600

    # Controls
    def _run(self, effects):
        for e in effects:
            if isinstance(e, Notify):
                self.notes.append(e.kind)
            elif isinstance(e, AddExclusion):
                self.places.append((e.latitude, e.longitude))
            elif isinstance(e, RequestLocation):
                self.requests += 1
                if self.answer:
                    self.at(*self.answer)

    def signal(self, *signals):
        for s in signals:
            self._run(self.engine.on_signal(s, self.now))
        return self

    def at(self, lat, lon, accuracy=None, speed=None):
        loc = Location(lat, lon, accuracy or self.accuracy, self.now, speed)
        self._run(self.engine.on_location(loc, self.now))
        return self

    def wait(self, seconds):
        end = self.now + seconds
        while (due := self.engine.next_timer) is not None and due <= end:
            self.now = max(due, self.now)
            self._run(self.engine.on_time(self.now))
        self.now = end
        return self

    def tap(self, action, session_id=None):
        m = self.engine.m
        current = m.closing if action.startswith("STOP") else m.session
        self._run(
            self.engine.on_action(Action(action), session_id or current.id, self.now)
        )
        return self

    @property
    def state(self):
        return self.engine.m.state

    def restart(self, down=0):
        """Go through real JSON, as storage does."""
        memory = Memory.from_dict(json.loads(json.dumps(self.engine.m.to_dict())))
        self.now += down
        self.engine = Engine(self.engine.cfg, self, memory=memory)
        self._run(self.engine.on_restart(self.now))
        return self.wait(0)


def parked(**settings) -> World:
    """Drive for ten minutes and park in the street."""
    w = World(**settings)
    return w.signal(ON).wait(600).signal(OFF).at(*STREET).wait(120)


def paying(**settings) -> World:
    """Park and open the parking app from the reminder; an hour passes."""
    return parked(**settings).tap("START_OPEN").wait(3600)


# --- Arrival -------------------------------------------------------------------


def test_normal_arrival_asks_once():
    w = parked()
    assert w.state is State.PARKED
    assert w.notes == ["start"]
    assert w.requests == 0, "the shortcut already sent a position"
    session = w.engine.m.session
    assert session.status is SessionStatus.UNKNOWN
    assert session.location.latitude == STREET[0]
    assert parked(start_repeats=0).wait(7200).notes == ["start"]


def test_opening_the_app_is_only_a_suspicion():
    w = parked().tap("START_OPEN")
    assert w.state is State.PARKING_SUSPECTED_ACTIVE
    assert w.engine.m.session.status is SessionStatus.SUSPECTED
    w._run(w.engine.confirm_started(w.now))
    assert w.engine.m.session.status is SessionStatus.USER_CONFIRMED


def test_home_is_silent():
    w = World().signal(ON).wait(600).signal(OFF).at(*HOME).wait(120)
    assert (w.state, w.notes, w.engine.m.session) == (State.PARKED, [], None)


def test_never_ask_here_again():
    w = parked(start_repeats=0).tap("START_NEVER")
    assert len(w.places) == 1
    w.wait(3600).signal(ON).wait(1800).signal(OFF).at(*FAR).wait(120)
    assert w.notes == ["start", "start"]
    w.wait(3600).signal(ON).wait(1800).signal(OFF).at(*STREET).wait(120)
    assert w.notes == ["start", "start"]


def test_never_ask_without_position_says_so():
    w = World().signal(ON).wait(600).signal(OFF).wait(300)
    assert w.tap("START_NEVER").notes == ["start", "never_failed"]
    assert w.places == []


def test_not_needed_means_no_stop_reminder():
    w = parked().tap("START_DECLINE").wait(3600)
    w.signal(ON).wait(120).at(*FAR).wait(3600)
    assert w.notes == ["start"]


@pytest.mark.parametrize(
    ("mode", "verdict", "asked"),
    [
        ("off", Paid.FREE_NOW, True),
        ("off", Paid.NOT_IN_ZONE, True),
        ("paid_hours", Paid.PAID, True),
        ("paid_hours", Paid.FREE_NOW, False),
        ("paid_hours", Paid.NOT_IN_ZONE, True),
        ("paid_zones", Paid.NOT_IN_ZONE, False),
        ("paid_zones", Paid.UNKNOWN, True),
    ],
)
def test_free_and_paid_parking(mode, verdict, asked):
    w = World(zone_filter=mode)
    w.zone_verdict = verdict
    w.signal(ON).wait(600).signal(OFF).at(*STREET).wait(120)
    assert w.notes == (["start"] if asked else [])


def test_app_opened_in_the_car_replaces_the_question():
    w = World().signal(ON).wait(600).signal(Signal.PARKING_APP_OPENED).wait(60)
    w.signal(OFF).at(*STREET).wait(120)
    assert w.notes == []
    assert w.state is State.PARKING_SUSPECTED_ACTIVE


# --- Not parking -----------------------------------------------------------------


def test_traffic_light_with_connected_phone_is_no_event():
    w = World().signal(ON, BT_ON).wait(300)
    assert (w.state, w.notes) == (State.DRIVING, [])


def test_traffic_light_with_motion_based_focus():
    w = World().signal(ON).wait(300).signal(OFF).wait(60).signal(ON).wait(600)
    assert (w.state, w.notes) == (State.DRIVING, [])


def test_traffic_jam_flapping():
    w = World().signal(ON)
    for _ in range(10):
        w.wait(120).signal(OFF).wait(70).signal(ON)
    assert (w.state, w.notes) == (State.DRIVING, [])


def test_crawling_in_a_jam_is_not_parking():
    w = World().signal(ON).wait(300).signal(OFF).wait(80)
    w.at(*STREET, speed=9).wait(60)
    assert (w.state, w.notes) == (State.DRIVING, [])


def test_focus_off_while_bluetooth_stays_connected():
    w = World().signal(BT_ON, BT_OFF).wait(20).signal(ON, BT_ON).wait(300)
    w.signal(OFF).at(*STREET).wait(120)
    assert (w.state, w.notes) == (State.DRIVING, [])
    w.signal(BT_OFF).at(*STREET).wait(120)
    assert (w.state, w.notes) == (State.PARKED, ["start"])


def test_bluetooth_without_disconnect_events_does_not_block():
    w = World().signal(ON, BT_ON).wait(300).signal(OFF).at(*STREET).wait(120)
    assert w.notes == ["start"]


def test_passenger_drop_off():
    w = World().signal(ON).wait(300).signal(OFF).at(*STREET).wait(45).signal(ON).wait(600)
    assert (w.state, w.notes) == (State.DRIVING, [])


def test_temporary_bluetooth_loss():
    w = World().signal(BT_ON).wait(300).signal(BT_OFF).wait(20).signal(BT_ON).wait(300)
    assert (w.state, w.notes) == (State.DRIVING, [])


def test_duplicate_signals():
    w = (
        World(start_repeats=0)
        .signal(ON, ON, ON)
        .wait(600)
        .signal(OFF, OFF)
        .wait(1)
        .signal(OFF)
    )
    w.at(*STREET).wait(120).signal(OFF).wait(600)
    assert w.notes == ["start"]


# --- Departure -------------------------------------------------------------------


def test_normal_departure():
    w = paying().signal(ON)
    assert (w.state, w.notes) == (State.POSSIBLE_DEPARTURE, ["start"])
    w.answer = FAR
    w.wait(120)
    assert w.state is State.DEPARTED
    assert w.notes == ["start", "stop"]
    assert w.engine.m.parked_location is None
    w.tap("STOP_DONE")
    assert (w.state, w.engine.m.closing) == (State.DRIVING, None)
    assert w.wait(7200).notes == ["start", "stop"]


def test_unanswered_stop_reminder_gets_one_follow_up_after_the_drive():
    w = paying().signal(ON)
    w.answer = FAR
    w.wait(1200).signal(OFF).at(*HOME).wait(3 * 3600)
    assert w.notes == ["start", "stop", "stop"]


def test_remind_me_later():
    w = paying().signal(ON)
    w.answer = FAR
    w.wait(120).tap("STOP_LATER").wait(590)
    assert w.notes == ["start", "stop"]
    w.wait(20)
    assert w.notes == ["start", "stop", "stop"]


def test_stop_reminder_can_wait_for_the_end_of_the_drive():
    w = paying(stop_when_stationary=True).signal(ON)
    w.answer = FAR
    assert w.wait(1200).notes == ["start"]
    assert w.signal(OFF).notes == ["start", "stop"]


def test_open_app_from_stop_reminder_is_not_a_new_session():
    w = paying().signal(ON)
    w.answer = FAR
    w.wait(120).tap("STOP_OPEN").wait(5).signal(Signal.PARKING_APP_OPENED).wait(300)
    w.signal(OFF).at(*FAR).wait(120)
    assert w.notes == ["start", "stop", "start"]


def test_returning_to_the_car_without_leaving():
    w = paying()
    w.answer = STREET
    w.signal(ON).wait(300).signal(OFF).wait(300)
    assert w.state is State.PARKING_SUSPECTED_ACTIVE
    assert w.notes == ["start"]
    assert w.engine.m.session.status is SessionStatus.SUSPECTED


def test_sitting_in_the_car_for_long_is_not_leaving():
    w = paying()
    w.answer = STREET
    w.signal(ON).wait(2400)
    assert (w.state, w.notes) == (State.POSSIBLE_DEPARTURE, ["start"])
    w.signal(OFF).wait(300)
    assert (w.state, w.notes) == (State.PARKING_SUSPECTED_ACTIVE, ["start"])


def test_returning_after_not_needed_does_not_ask_again():
    w = parked().tap("START_DECLINE").wait(1200)
    w.signal(ON).wait(200).signal(OFF).at(*STREET).wait(300)
    assert (w.state, w.notes) == (State.PARKED, ["start"])


def test_gps_drift_is_not_leaving():
    w = paying().signal(ON).wait(5)
    w.at(STREET[0] + 0.002, STREET[1], accuracy=190)
    assert w.state is State.POSSIBLE_DEPARTURE


def test_departure_without_any_position():
    w = paying().signal(ON).wait(590)
    assert w.notes == ["start"]
    assert w.wait(20).notes == ["start", "stop"]
    assert w.requests <= 3 + 1


def test_gear_confirms_departure_at_once():
    w = paying().signal(ON).wait(5).signal(Signal.GEAR_DRIVE)
    assert w.notes == ["start", "stop"]


def test_short_drive_to_another_paid_spot():
    w = paying().signal(ON).wait(50).signal(OFF).wait(5).at(*FAR).wait(300)
    assert w.notes == ["start", "stop", "start"]


def test_unanswered_question_is_configurable():
    w = parked(start_repeats=0).wait(3600).signal(ON)
    w.answer = FAR
    assert w.wait(1200).notes == ["start"]
    w = parked(start_repeats=0, remind_stop_unanswered=True).wait(3600).signal(ON)
    w.answer = FAR
    assert w.wait(1200).notes == ["start", "stop"]


def test_unanswered_in_a_known_paid_zone_still_gets_a_stop_reminder():
    w = World(zone_filter="paid_hours", start_repeats=0)
    w.zone_verdict = Paid.PAID
    w.signal(ON).wait(600).signal(OFF).at(*STREET).wait(3600).signal(ON)
    w.answer = FAR
    assert w.wait(1200).notes == ["start", "stop"]


# --- Repeating the question ---------------------------------------------------


def test_unanswered_question_repeats_and_then_gives_up():
    w = parked()
    assert w.wait(650).notes == ["start"] * 2
    assert w.wait(5 * 3600).notes == ["start"] * 4


@pytest.mark.parametrize(
    "answer", ["START_OPEN", "START_DONE", "START_DECLINE", "START_MUTE", "START_NEVER"]
)
def test_every_answer_ends_the_repeats(answer):
    assert parked().wait(650).tap(answer).wait(3600).notes == ["start"] * 2


def test_already_started_leads_to_a_stop_reminder():
    w = parked().tap("START_DONE")
    assert w.engine.m.session.status is SessionStatus.USER_CONFIRMED
    w.wait(3600).signal(ON)
    w.answer = FAR
    assert w.wait(120).notes == ["start", "stop"]


def test_repeats_end_when_driving_off_or_when_parking_becomes_free():
    w = parked().wait(60).signal(ON).wait(3600)
    assert w.notes == ["start"]
    w = World(zone_filter="paid_hours")
    w.zone_verdict = Paid.PAID
    w.signal(ON).wait(600).signal(OFF).at(*STREET).wait(120)
    w.zone_verdict = Paid.FREE_NOW
    assert w.wait(3600).notes == ["start"]


def test_not_again_today():
    w = parked().tap("START_MUTE").wait(1800)
    w.signal(ON).wait(1200).signal(OFF).at(*FAR).wait(1800)
    assert w.notes == ["start"]
    # Only questions are off: a session that is started anyway is still guarded.
    w.signal(Signal.PARKING_APP_OPENED).wait(600).restart().signal(ON)
    w.answer = STREET
    assert w.wait(120).notes == ["start", "stop"]
    w.tap("STOP_DONE").wait(6 * 3600).signal(OFF).at(*FAR).wait(120)
    assert w.notes == ["start", "stop", "start"], "on again after midnight"


def test_questions_can_be_turned_back_on():
    w = parked().tap("START_MUTE").wait(600)
    w.engine.unmute()
    w.signal(ON).wait(1200).signal(OFF).at(*FAR).wait(120)
    assert w.notes == ["start", "start"]


def test_start_tapped_after_driving_off():
    w = parked().signal(ON).wait(100).tap("START_OPEN")
    w.answer = FAR
    assert w.wait(60).notes == ["start", "stop"]


# --- Bad data and outages -----------------------------------------------------------


def test_missing_gps_asks_the_phone_once_and_still_reminds():
    w = World().signal(ON).wait(600).signal(OFF).wait(300)
    assert (w.requests, w.notes) == (1, ["start"])
    w = World(remind_when_location_unknown=False)
    assert w.signal(ON).wait(600).signal(OFF).wait(300).notes == []


def test_stale_position_is_not_used():
    w = World().signal(ON).at(*HOME).wait(1800).signal(OFF).wait(300)
    assert w.requests == 1
    assert w.notes == ["start"], "the old position at home must not silence this"


def test_inaccurate_gps_waits_for_a_better_fix():
    w = World().signal(ON).wait(600).signal(OFF).at(*HOME, accuracy=3000).wait(91)
    assert (w.state, w.requests, w.notes) == (State.POSSIBLE_PARKING, 1, [])
    w.at(*HOME, accuracy=2500)
    assert w.state is State.POSSIBLE_PARKING
    w.at(*HOME, accuracy=20)
    assert (w.state, w.notes) == (State.PARKED, [])


def test_missed_driving_signal():
    assert World().signal(OFF).at(*STREET).wait(120).notes == ["start"]


def test_restart_while_parked_keeps_the_session():
    w = paying()
    session = w.engine.m.session
    w.restart(600)
    assert w.engine.m.session == session
    w.signal(ON)
    w.answer = FAR
    assert w.wait(120).notes == ["start", "stop"]


def test_restart_during_parking_check():
    w = World().signal(ON).wait(600).signal(OFF).at(*STREET).wait(30).restart(120)
    w.answer = STREET
    assert w.wait(60).notes == ["start"]


def test_long_outage_during_parking_check():
    w = World().signal(ON).wait(600).signal(OFF).wait(30).restart(7200).wait(600)
    assert (w.state, w.notes) == (State.UNKNOWN, [])


def test_outage_during_departure_still_reminds():
    w = paying().signal(ON).wait(10).restart(3 * 3600)
    assert w.notes == ["start", "stop"]


def test_unknown_after_no_signals():
    w = World()
    assert w.state is State.UNKNOWN
    assert w.signal(ON).wait(13 * 3600).state is State.UNKNOWN


def test_coordinates_expire():
    w = World().signal(ON).wait(600).signal(OFF).at(*HOME).wait(25 * 3600)
    assert w.state is State.IDLE
    assert "52." not in json.dumps(w.engine.m.to_dict())
    w = paying().wait(40 * 3600)
    assert w.state is State.PARKING_SUSPECTED_ACTIVE, "multi-day parking is kept"
    assert w.wait(40 * 3600).state is State.IDLE


def test_old_buttons_are_ignored():
    w = parked()
    w.tap("START_OPEN", "ffffffffffff")
    w.tap("STOP_DONE", "ffffffffffff")
    assert w.engine.m.session.status is SessionStatus.UNKNOWN


def test_every_decision_is_explained():
    w = parked()
    assert w.engine.m.evidence == ["+20 stayed stopped", "+40 focus off"]
    assert w.engine.m.score == 60


def test_moving_the_car_briefly_after_paid_hours_began():
    w = World(zone_filter="paid_hours")
    w.zone_verdict = Paid.FREE_NOW
    w.signal(ON).wait(600).signal(OFF).at(*STREET).wait(120)
    assert w.notes == []
    w.wait(3 * 3600)
    w.zone_verdict = Paid.PAID
    w.signal(ON).wait(300).signal(OFF).at(*STREET).wait(120)
    assert w.notes == ["start"]


def test_muted_day_in_a_paid_zone_is_really_quiet():
    w = World(zone_filter="paid_hours")
    w.zone_verdict = Paid.PAID
    w.signal(ON).wait(600).signal(OFF).at(*STREET).wait(120).tap("START_MUTE")
    w.signal(ON).wait(1200).signal(OFF).at(*FAR).wait(1200).signal(ON)
    w.answer = STREET
    assert w.wait(1200).notes == ["start"]


def test_free_overnight_then_paid_in_the_morning():
    w = World(zone_filter="paid_hours", start_repeats=0)
    w.zone_verdict = Paid.FREE_NOW
    w.signal(ON).wait(600).signal(OFF).at(*STREET).wait(36 * 3600)
    assert (w.notes, w.requests) == ([], 0)
    w.zone_verdict = Paid.PAID
    w.wait(1800)
    assert w.notes == ["start"]
    w.tap("START_OPEN").wait(3600).signal(ON)
    w.answer = FAR
    assert w.wait(120).notes == ["start", "stop"]


def test_no_morning_question_after_leaving():
    w = World(zone_filter="paid_hours")
    w.zone_verdict = Paid.FREE_NOW
    w.signal(ON).wait(600).signal(OFF).at(*STREET).wait(3600).signal(ON).wait(60)
    w.zone_verdict = Paid.PAID
    assert w.wait(3600).notes == []


def test_unanswered_in_the_evening_is_asked_again_in_the_morning():
    w = World(zone_filter="paid_hours")
    w.zone_verdict = Paid.PAID
    w.signal(ON).wait(600).signal(OFF).at(*STREET).wait(120)
    w.zone_verdict = Paid.FREE_NOW
    w.wait(12 * 3600)
    assert w.notes == ["start"]
    w.zone_verdict = Paid.PAID
    assert len(w.wait(1800).notes) > 1
