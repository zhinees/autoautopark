"""The integration inside a real Home Assistant core, with a pretend phone."""

from datetime import timedelta
import json
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.diagnostics import REDACTED
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.autoautopark.const import DOMAIN
from custom_components.autoautopark.diagnostics import (
    async_get_config_entry_diagnostics,
)

TRACKER = "device_tracker.phone"
STREET = (52.3700, 5.2200)
FAR = (52.3900, 5.2500)
HOME = (52.3500, 5.2000)


class Phone:
    """Pretend phone that signals, moves, receives and taps."""

    def __init__(self, hass, freezer, calls):
        self.hass, self.freezer, self.calls = hass, freezer, calls
        self.context = None

    async def signal(self, name, **extra):
        await self.hass.services.async_call(
            DOMAIN,
            "signal",
            {"signal": name, **extra},
            blocking=True,
            context=self.context,
        )
        await self.hass.async_block_till_done()

    async def move(self, place, accuracy=10, state="not_home"):
        self.hass.states.async_set(
            TRACKER,
            state,
            {"latitude": place[0], "longitude": place[1], "gps_accuracy": accuracy},
        )
        await self.hass.async_block_till_done()

    async def wait(self, seconds, step=15):
        for _ in range(0, seconds, step):
            self.freezer.tick(timedelta(seconds=step))
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()

    async def tap(self, title):
        for call in reversed(self.calls):
            for action in call.data.get("data", {}).get("actions", []):
                if action["title"] == title:
                    self.hass.bus.async_fire(
                        "mobile_app_notification_action", {"action": action["action"]}
                    )
                    await self.hass.async_block_till_done()
                    return action
        raise AssertionError(f"no button {title}")

    @property
    def messages(self):
        return [c.data["message"] for c in self.calls if c.data.get("title")]


def entry_for(person="person.a", vehicle="Auto", notify="mobile_app_phone", **options):
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"{person} {vehicle}",
        unique_id=f"{person}_{vehicle}",
        data={"person": person, "device_tracker": TRACKER, "vehicle": vehicle},
        options={
            "notify_action": notify,
            "language": "nl",
            "provider": "Q-Park",
            "excluded_zones": ["zone.house"],
            **options,
        },
    )


@pytest.fixture
async def phone(hass: HomeAssistant, freezer: FrozenDateTimeFactory):
    hass.states.async_set(
        "zone.house", "0", {"latitude": HOME[0], "longitude": HOME[1], "radius": 100}
    )
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    phone = Phone(hass, freezer, calls)
    await phone.move(HOME)
    return phone


async def add(hass, entry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def state(hass, entry, key="state"):
    from homeassistant.helpers import entity_registry as er

    eid = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_{key}"
    )
    return hass.states.get(eid)


async def drive_and_park(phone, place=STREET):
    await phone.signal("driving_focus_on")
    await phone.wait(600, 60)
    await phone.signal("driving_focus_off")
    await phone.move(place)
    await phone.wait(105)


async def test_full_trip(hass, phone):
    entry = await add(hass, entry_for())
    await drive_and_park(phone)
    assert phone.messages == ["Wil je parkeren starten?"]
    sent = phone.calls[-1].data
    assert sent["title"] == "AutoAutoPark"
    assert [a["title"] for a in sent["data"]["actions"]] == [
        "Open Q-Park",
        "Al gestart",
        "Niet nodig",
        "Vandaag niet meer",
        "Hier nooit meer vragen",
    ]
    assert sent["data"]["push"] == {"interruption-level": "time-sensitive"}

    assert sent["data"]["url"].endswith("AutoAutoPark%20Open%20Q-Park")
    tapped = await phone.tap("Open Q-Park")
    assert tapped["uri"] == "shortcuts://run-shortcut?name=AutoAutoPark%20Open%20Q-Park"
    assert state(hass, entry).state == "parking_suspected_active"
    assert state(hass, entry, "session").state == "suspected"

    await phone.wait(3600, 600)
    await phone.signal("driving_focus_on")
    await phone.wait(75)
    assert phone.calls[-1].data["message"] == "request_location_update"
    await phone.move(FAR)
    assert phone.messages[-1] == "Vergeet je parkeeractie niet te stoppen."
    assert [a["title"] for a in phone.calls[-1].data["data"]["actions"]] == [
        "Open Q-Park",
        "Al gestopt",
        "Herinner mij later",
    ]
    assert state(hass, entry, "session").state == "stop_reminder_open"
    await phone.tap("Al gestopt")
    assert state(hass, entry, "session").state == "none"
    assert state(hass, entry).state == "driving"
    assert len(phone.messages) == 2


async def test_home_zone_with_any_name(hass, phone):
    await add(hass, entry_for())
    await drive_and_park(phone, HOME)
    assert phone.messages == []


async def test_english_and_other_provider(hass, phone):
    await add(hass, entry_for(language="en", provider="EasyPark"))
    await drive_and_park(phone)
    assert phone.messages == ["Do you want to start parking?"]
    button = await phone.tap("Open EasyPark")
    assert button["uri"].endswith("AutoAutoPark%20Open%20EasyPark")


async def test_never_ask_again_survives_and_can_be_undone(hass, phone):
    entry = await add(hass, entry_for())
    await drive_and_park(phone)
    await phone.tap("Hier nooit meer vragen")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(entry.runtime_data.exclusions) == 1

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "places"}
    )
    done = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"keep": []}
    )
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert entry.runtime_data.exclusions == []


async def test_restart_during_a_session(hass, phone):
    entry = await add(hass, entry_for())
    await drive_and_park(phone)
    await phone.tap("Open Q-Park")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await phone.wait(600, 60)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, entry).state == "parking_suspected_active"
    await phone.signal("driving_focus_on")
    await phone.move(FAR)
    assert phone.messages[-1].startswith("Vergeet")


async def test_restored_tracker_position_is_ignored(hass, phone):
    entry = await add(hass, entry_for())
    hass.states.async_set(TRACKER, "unavailable")
    await hass.async_block_till_done()
    await phone.move(STREET)
    assert entry.runtime_data.engine.location is None


async def test_unreachable_phone_is_reported(hass, phone):
    entry = await add(hass, entry_for(notify="mobile_app_gone"))
    await drive_and_park(phone)
    assert "mobile_app_gone" in state(hass, entry).attributes["last_error"]
    with pytest.raises(HomeAssistantError):
        await entry.runtime_data.async_test_notification()


async def test_test_notification_is_sent_like_the_stop_reminder(hass, phone):
    entry = await add(hass, entry_for())
    await entry.runtime_data.async_test_notification()
    push = phone.calls[-1].data["data"]["push"]
    assert push["interruption-level"] == "critical"
    assert push["sound"] == {"name": "default", "critical": 1, "volume": 0.5}


@pytest.mark.parametrize(
    ("options", "level"),
    [({}, "critical"), ({"stop_critical": False}, "time-sensitive")],
)
async def test_only_the_stop_reminder_is_critical(hass, phone, options, level):
    entry = await add(hass, entry_for(**options))
    await drive_and_park(phone)
    assert phone.calls[-1].data["data"]["push"] == {
        "interruption-level": "time-sensitive"
    }
    await phone.tap("Open Q-Park")
    await phone.wait(3600, 600)
    await phone.signal("driving_focus_on")
    await phone.move(FAR)
    assert phone.messages[-1].startswith("Vergeet")
    assert phone.calls[-1].data["data"]["push"]["interruption-level"] == level
    assert entry.runtime_data.last_error is None


async def test_practice_trip(hass, phone):
    entry = await add(hass, entry_for())
    manager = entry.runtime_data
    before, tracker = manager.engine.m.to_dict(), hass.states.get(TRACKER)
    buttons = [s.entity_id for s in hass.states.async_all("button")]
    button = next(b for b in buttons if b.endswith(("practice_trip", "oefenrit")))

    async def press():
        await hass.services.async_call(
            "button", "press", {"entity_id": button}, blocking=True
        )

    await press()
    await phone.wait(15, 5)
    assert phone.messages == ["Oefenrit: Wil je parkeren starten?"]
    await phone.tap("Open Q-Park")
    await phone.signal("parking_app_opened")
    await phone.wait(50, 10)
    assert len(phone.messages) == 1, "time to switch Driving Focus on"
    await phone.wait(15, 5)
    assert phone.messages[-1] == "Oefenrit: Vergeet je parkeeractie niet te stoppen."
    push = phone.calls[-1].data["data"]["push"]
    assert push["interruption-level"] == "critical"
    await phone.tap("Herinner mij later")
    await phone.wait(70, 10)
    assert len(phone.messages) == 3
    await phone.tap("Al gestopt")
    await phone.signal("parking_app_opened")
    assert not manager.practice.running
    assert manager.engine.m.to_dict() == before, "the real state is untouched"
    assert hass.states.get(TRACKER) is tracker

    # Tapping the notification itself opens the app, which counts as an answer.
    await press()
    await phone.wait(15, 5)
    assert phone.calls[-1].data["data"]["url"].startswith("shortcuts://")
    await phone.signal("parking_app_opened")
    await phone.wait(65, 5)
    assert phone.messages[-1] == "Oefenrit: Vergeet je parkeeractie niet te stoppen."
    await phone.tap("Al gestopt")

    # Answers that would have lasting effects do not have them here.
    for answer in ("Hier nooit meer vragen", "Vandaag niet meer"):
        await press()
        await phone.wait(15, 5)
        await phone.tap(answer)
        assert not manager.practice.running
    assert manager.exclusions == []
    assert manager.engine.m.muted_until == 0

    # No answer: it ends by itself.
    await press()
    await phone.wait(1900, 100)
    assert not manager.practice.running
    assert phone.calls[-1].data["message"] == "clear_notification"

    await phone.wait(200, 50)
    await drive_and_park(phone)
    await phone.tap("Open Q-Park")
    with pytest.raises(HomeAssistantError):
        await press()


async def test_users_only_signal_for_themselves(hass, phone):
    people = {}
    for name in ("a", "b"):
        user = await hass.auth.async_create_user(name, group_ids=["system-users"])
        hass.states.async_set(f"person.{name}", "home", {"user_id": user.id})
        people[name] = user
    other_calls = async_mock_service(hass, "notify", "mobile_app_other")
    a = await add(hass, entry_for("person.a"))
    b = await add(hass, entry_for("person.b", notify="mobile_app_other"))

    phone.context = Context(user_id=people["b"].id)
    await phone.signal("driving_focus_on")
    assert (state(hass, a).state, state(hass, b).state) == ("unknown", "driving")
    with pytest.raises(HomeAssistantError):
        await phone.signal("driving_focus_on", driver="person.a")
    await phone.wait(600, 60)
    await phone.signal("driving_focus_off")
    await phone.move(STREET)
    await phone.wait(105)
    assert phone.messages == []
    assert len(other_calls) == 1

    stranger = await hass.auth.async_create_user("c")
    phone.context = Context(user_id=stranger.id)
    with pytest.raises(ServiceValidationError):
        await phone.signal("driving_focus_on")


async def test_multiple_vehicles_are_separate(hass, phone):
    tesla = await add(hass, entry_for(vehicle="Tesla"))
    van = await add(hass, entry_for(vehicle="Van"))
    with pytest.raises(ServiceValidationError):
        await phone.signal("driving_focus_on")
    await phone.signal("vehicle_bluetooth_connected", vehicle="tesla")
    await phone.signal("vehicle_bluetooth_disconnected", vehicle="tesla")
    await phone.move(STREET)
    await phone.wait(105)
    await phone.tap("Open Q-Park")
    await phone.signal("vehicle_bluetooth_connected", vehicle="van")
    await phone.move(FAR)
    await phone.wait(900, 60)
    assert state(hass, tesla).state == "parking_suspected_active"
    assert state(hass, van).state == "driving"
    assert len(phone.messages) == 1


async def test_gear_sensor(hass, phone):
    hass.states.async_set("sensor.gear", "p")
    entry = await add(hass, entry_for(gear_entity="sensor.gear"))
    hass.states.async_set("sensor.gear", "unavailable")
    hass.states.async_set("sensor.gear", "p")
    await hass.async_block_till_done()
    assert state(hass, entry).state == "unknown", "waking up is not parking"
    hass.states.async_set("sensor.gear", "d")
    await hass.async_block_till_done()
    assert state(hass, entry).state == "driving"
    hass.states.async_set("sensor.gear", "p")
    await phone.move(STREET)
    await phone.wait(105)
    assert len(phone.messages) == 1


async def test_nothing_private_in_states_or_diagnostics(hass, phone):
    entry = await add(hass, entry_for(event_log=True))
    await drive_and_park(phone)
    await phone.tap("Hier nooit meer vragen")
    states = json.dumps(
        [s.as_dict() for s in hass.states.async_all(["sensor", "button"])], default=str
    )
    dump = await async_get_config_entry_diagnostics(hass, entry)
    for text in (states, json.dumps(dump, default=str)):
        assert "52.37" not in text
        assert "5.22" not in text
    assert dump["config"]["device_tracker"] == REDACTED
    assert "phone" not in json.dumps(dump)
    assert dump["log"]


async def test_buttons(hass, phone):
    entry = await add(hass, entry_for())
    await drive_and_park(phone, HOME)
    from homeassistant.helpers import entity_registry as er

    for key, status in (
        ("confirm_started", "user_confirmed"),
        ("confirm_stopped", "ended"),
    ):
        eid = er.async_get(hass).async_get_entity_id(
            "button", DOMAIN, f"{entry.entry_id}_{key}"
        )
        await hass.services.async_call(
            "button", "press", {"entity_id": eid}, blocking=True
        )
        assert state(hass, entry, "session").state == status


async def test_setup_screens(hass, phone):
    hass.config.latitude, hass.config.longitude = HOME
    hass.states.async_set("person.a", "home", {"friendly_name": "Sam"})
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert flow["type"] is FlowResultType.FORM, flow
    with patch("custom_components.autoautopark.async_setup_entry", return_value=True):
        flow = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {"person": "person.a", "device_tracker": TRACKER, "vehicle": "Tesla"},
        )
        assert flow["step_id"] == "phone"
        fields = {str(k): k for k in flow["data_schema"].schema}
        assert fields["zone_filter"].description["suggested_value"] == "paid_hours"
        done = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {
                "notify_action": "mobile_app_phone",
                "language": "nl",
                "provider": "My Own App",
                "excluded_zones": ["zone.house"],
                "zone_filter": "paid_hours",
            },
        )
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert done["title"] == "Sam – Tesla"


async def test_option_screens(hass, phone):
    entry = await add(hass, entry_for())
    for step, answers in {
        "detection": {
            "parking_confirm_s": 120,
            "parking_threshold": 60,
            "departure_threshold": 70,
            "departure_distance_m": 200,
            "remind_later_s": 300,
            "start_repeats": 2,
            "start_repeat_s": 900,
            "remind_when_location_unknown": True,
            "remind_stop_unanswered": True,
            "stop_when_stationary": False,
            "event_log": True,
        },
        "vehicle": {"gear_entity": "sensor.gear"},
        "zones": {"zone_filter": "off"},
        "phone": {
            "notify_action": "mobile_app_phone",
            "language": "en",
            "provider": "Q-Park",
            "excluded_zones": [],
            "stop_critical": False,
        },
    }.items():
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        flow = await hass.config_entries.options.async_configure(
            flow["flow_id"], {"next_step_id": step}
        )
        assert flow["type"] is FlowResultType.FORM, step
        done = await hass.config_entries.options.async_configure(flow["flow_id"], answers)
        assert done["type"] is FlowResultType.CREATE_ENTRY, step
        await hass.async_block_till_done()
    assert entry.runtime_data.engine.cfg.parking_confirm_s == 120
    assert entry.runtime_data.engine.cfg.remind_stop_unanswered is True
    assert entry.options["gear_entity"] == "sensor.gear", (
        "pages keep each other's answers"
    )
    assert entry.options["language"] == "en"


async def test_zone_download(hass, phone, aioclient_mock):
    from datetime import date

    from custom_components.autoautopark.parking_data import BASE_URL, DATASETS

    from .test_parking_data import frame, tables

    raw = tables([frame(d, 900, 1800) for d in ("MAANDAG", "DINSDAG")])
    # At the other end of the country: the zones do not depend on where home is.
    hass.config.latitude, hass.config.longitude = 50.85, 5.70
    for name, (dataset, _) in DATASETS.items():
        aioclient_mock.get(f"{BASE_URL}/{dataset}.json", json=raw[name])
    entry = await add(hass, entry_for(zone_filter="paid_hours"))
    await hass.async_block_till_done(wait_background_tasks=True)
    zones = entry.runtime_data.zone_store.zones
    assert len(zones) == 1
    assert zones.date == date.today().isoformat()
    sent = " ".join(str(c[1]) for c in aioclient_mock.mock_calls)
    assert "52.3" not in sent, "no location may leave the house"
    sensor = state(hass, entry, "parking_zone")
    assert sensor.attributes["paid_areas"] == 1, "the sensor follows the download"

    # A Tuesday, inside the paid area of the test tables.
    phone.freezer.move_to("2026-12-22 11:00:00+00:00")
    await drive_and_park(phone, (52.355, 5.205))
    assert state(hass, entry, "parking_zone").state == "paid"
    assert len(phone.messages) == 1
    await phone.tap("Niet nodig")
    # Same place in the evening, after a longer drive: free, so no question.
    phone.freezer.move_to("2026-12-22 21:00:00+00:00")
    await phone.signal("driving_focus_on")
    await phone.wait(1200, 60)
    await phone.signal("driving_focus_off")
    await phone.move((52.355, 5.205))
    await phone.wait(105)
    assert state(hass, entry, "parking_zone").state == "free_now"
    assert len(phone.messages) == 1

    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/{DATASETS['usage'][0]}.json", status=503)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "update_parking_data", {}, blocking=True)
    assert entry.runtime_data.zone_store.zones is zones, "old data is kept"


async def test_data_of_an_older_version_is_replaced(
    hass, phone, hass_storage, aioclient_mock
):
    """0.1.1 kept only the zones near home, so its file may not be reused."""
    from datetime import date

    from custom_components.autoautopark.parking_data import BASE_URL, DATASETS

    from .test_parking_data import frame, tables

    hass_storage[f"{DOMAIN}.parking_data"] = {
        "version": 1,
        "key": f"{DOMAIN}.parking_data",
        "data": {"version": 1, "date": date.today().isoformat(), "areas": []},
    }
    raw = tables([frame("DINSDAG", 900, 1800)])
    for name, (dataset, _) in DATASETS.items():
        aioclient_mock.get(f"{BASE_URL}/{dataset}.json", json=raw[name])
    entry = await add(hass, entry_for(zone_filter="paid_hours", zone_radius_km=40))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(entry.runtime_data.zone_store.zones) == 1


async def test_translations_match(hass):
    from pathlib import Path

    def keys(node, path=""):
        if not isinstance(node, dict):
            return {path}
        return set().union(*(keys(v, f"{path}.{k}") for k, v in node.items()))

    folder = Path(__file__).parent.parent / "custom_components/autoautopark/translations"
    en, nl = (json.loads((folder / f"{x}.json").read_text()) for x in ("en", "nl"))
    assert keys(en) == keys(nl)
    assert await async_setup_component(hass, DOMAIN, {})


async def test_blueprint(hass, phone):
    from pathlib import Path
    import shutil

    source = Path(__file__).parent.parent / "home-assistant/blueprints/automation"
    target = Path(hass.config.path("blueprints/automation/autoautopark"))
    existed = target.parent.exists()
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy(source / "autoautopark/vehicle_signal.yaml", target)
    try:
        entry = await add(hass, entry_for(vehicle="Van"))
        hass.states.async_set("binary_sensor.ignition", "off")
        inputs = {
            "sensor": "binary_sensor.ignition",
            "driver": "person.a",
            "vehicle": "Van",
        }
        blueprint = {"path": "autoautopark/vehicle_signal.yaml", "input": inputs}
        config = {"automation": {"use_blueprint": blueprint}}
        assert await async_setup_component(hass, "automation", config)
        await hass.async_block_till_done()
        hass.states.async_set("binary_sensor.ignition", "on")
        await hass.async_block_till_done()
        assert state(hass, entry).state == "driving"
    finally:
        shutil.rmtree(target)
        if not existed:
            target.parent.rmdir()


async def test_mute_until_local_midnight(hass, phone):
    await hass.config.async_set_time_zone("Europe/Amsterdam")
    phone.freezer.move_to("2026-12-22 22:00:00+00:00")  # 23:00 in Amsterdam
    entry = await add(hass, entry_for())
    await drive_and_park(phone)
    await phone.tap("Vandaag niet meer")
    muted = entry.runtime_data.engine.m.muted_until
    from datetime import UTC, datetime

    assert datetime.fromtimestamp(muted, UTC).isoformat() == "2026-12-22T23:00:00+00:00"
