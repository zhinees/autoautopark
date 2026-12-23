# Testing

## Automated, simulated

    python3.14 -m venv .venv && . .venv/bin/activate
    pip install -r requirements-test.txt
    pytest

| Situation | Test |
|---|---|
| Normal arrival and departure | `test_engine`, `test_integration::test_full_trip` |
| Home, excluded places, "never ask" | both |
| Free and paid parking | `test_engine`, `test_parking_data` |
| Traffic lights, jams, drop-off | `test_engine` |
| Temporary Bluetooth loss, duplicates | `test_engine` |
| Return without departure | `test_engine` |
| Unknown status, missing, stale or wrong GPS | `test_engine` |
| Home Assistant offline or restarted | `test_engine`, `test_integration` |
| Several users and vehicles | `test_integration` |
| Privacy of states and diagnostics | `test_integration` |
| Install, update, rollback | `test_skill` |

## End to end, with a pretend phone

`tests/e2e/run.py` drives a fresh, running Home Assistant through its real API. A pretend
iPhone registers with the real Companion App integration, sends positions, receives
pushes on a local server and taps buttons. Use an empty config folder:

    mkdir /tmp/aap && cp tests/e2e/configuration.yaml /tmp/aap
    python3 skills/autoautopark/scripts/aap.py install --config-dir /tmp/aap --yes
    hass -c /tmp/aap &
    python3 tests/e2e/run.py

## Live data

`parking-data/validate_live.py` runs the zone module against the live RDW tables. On 23
December 2026 it loaded 2,216 paid areas, 2,202 of them with paid hours. City squares in
Amsterdam, Utrecht and Almere were found to be paid at noon, and open water was unknown.
The hours have not been compared with street signs.

## Not covered by any of this

Nothing above involves a real iPhone, real iOS automations or a real car. Check these
yourself, and note the date, iOS version and result:

- [ ] The automations run while the iPhone is locked
- [ ] "Get Current Location" works from an automation while locked
- [ ] Driving Focus follows the car's Bluetooth: on when you get in, off when you leave
- [ ] The stop reminder, a critical alert, is shown during Driving Focus (a time-sensitive one was
      held back on iOS 27.2, 23 December 2026)
- [ ] The button opens the parking app, also from the lock screen
- [ ] A normal trip gives one start and one stop reminder
- [ ] A traffic jam and a fuel stop
- [ ] Fetching something from the car during a session
- [ ] Arriving home stays silent
- [ ] The fallback reminder sounds in flight mode
- [ ] Battery, as described in [battery.md](battery.md)
