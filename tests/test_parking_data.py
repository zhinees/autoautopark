"""Zone lookup, on made-up rows in the format of the RDW tables."""

from datetime import date, datetime

import pytest

from custom_components.autoautopark.engine import Paid
from custom_components.autoautopark.parking_data import (
    ParkingZones,
    build_cache,
    edge_distance,
    parse_wkt,
    special_days,
)

TODAY = date(2026, 12, 23)  # a Wednesday
SQUARE = "POLYGON ((5.20 52.35, 5.21 52.35, 5.21 52.36, 5.20 52.36, 5.20 52.35))"
OTHER = "MULTIPOLYGON (((5.22 52.35, 5.23 52.35, 5.23 52.36, 5.22 52.35)))"


def frame(day, start, end, **extra):
    return {
        "areamanagerid": "1",
        "regulationid": "R1",
        "startdatetimeframe": "20140101000000",
        "enddatetimeframe": "29991231235959",
        "daytimeframe": day,
        "starttimetimeframe": str(start),
        "endtimetimeframe": str(end),
        "claimrightpossible": "J",
        "farecalculationcode": "TAR01",
        **extra,
    }


def tables(frames):
    area = {"areamanagerid": "1", "startdatearea": "2013-01-01T00:00:00.000"}
    return {
        "usage": [
            {
                "areamanagerid": "1",
                "usageid": "BETAALDP",
                "usageiddesc": "Betaald Parkeren",
            },
            {"areamanagerid": "1", "usageid": "VERGUNP", "usageiddesc": "Vergunning"},
        ],
        "area": [
            {"areamanagerid": "1", "areaid": "A", "usageid": "BETAALDP"},
            {"areamanagerid": "1", "areaid": "P", "usageid": "VERGUNP"},
            {"areamanagerid": "1", "areaid": "OLD", "usageid": "BETAALDP"},
        ],
        "geometry": [
            {**area, "areaid": "A", "areageometryastext": SQUARE},
            {**area, "areaid": "P", "areageometryastext": OTHER},
            {
                **area,
                "areaid": "OLD",
                "enddatearea": "2020-01-01T00:00:00.000",
                "areageometryastext": OTHER,
            },
        ],
        "area_regulation": [
            {
                "areamanagerid": "1",
                "areaid": "A",
                "regulationid": "R1",
                "startdatearearegulation": "20140101",
            }
        ],
        "time_frame": frames,
    }


def zones(*frames):
    return ParkingZones(build_cache(tables(list(frames)), TODAY))


INSIDE = (52.355, 5.205, 10)


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        (datetime(2026, 12, 23, 12, 0), Paid.PAID),
        (datetime(2026, 12, 23, 8, 30), Paid.PAID),  # starts within the hour
        (datetime(2026, 12, 23, 7, 30), Paid.FREE_NOW),
        (datetime(2026, 12, 23, 18, 0), Paid.FREE_NOW),
        (datetime(2026, 12, 24, 12, 0), Paid.FREE_NOW),  # no frame on Thursday
    ],
)
def test_paid_hours(when, expected):
    assert zones(frame("WOENSDAG", 900, 1800)).lookup(*INSIDE, when)[0] is expected


def test_until_midnight_and_next_morning():
    z = zones(frame("WOENSDAG", 1800, 2400), frame("DONDERDAG", 0, 200))
    assert z.lookup(*INSIDE, datetime(2026, 12, 23, 23, 59))[0] is Paid.PAID
    assert z.lookup(*INSIDE, datetime(2026, 12, 24, 1, 0))[0] is Paid.PAID
    assert z.lookup(*INSIDE, datetime(2026, 12, 24, 3, 0))[0] is Paid.FREE_NOW


def test_places():
    z = zones(frame("WOENSDAG", 900, 1800))
    noon = datetime(2026, 12, 23, 12)
    assert len(z) == 1, "permit zones and expired areas are left out"
    assert z.lookup(*INSIDE, noon) == (Paid.PAID, "1_A")
    # 34 m outside the edge: could be inside, given the accuracy.
    assert z.lookup(52.355, 5.2105, 50, noon)[0] is Paid.PAID
    assert z.lookup(52.355, 5.2105, 5, noon)[0] is Paid.NOT_IN_ZONE
    assert z.lookup(52.355, 5.225, 10, noon)[0] is Paid.NOT_IN_ZONE
    assert z.lookup(51.0, 4.0, 10, noon)[0] is Paid.UNKNOWN


def test_missing_or_free_rules_are_not_called_free():
    noon = datetime(2026, 12, 23, 12)
    assert zones().lookup(*INSIDE, noon)[0] is Paid.UNKNOWN
    expired = frame("WOENSDAG", 900, 1800, enddatetimeframe="20201231000000")
    assert zones(expired).lookup(*INSIDE, noon)[0] is Paid.UNKNOWN


def test_unknown_day_names_are_never_free():
    """Names like these occur in the real tables."""
    z = zones(frame("WOENSDAG", 900, 1800), frame("VOETBAL1800", 1800, 2300))
    assert z.lookup(*INSIDE, datetime(2026, 12, 23, 12))[0] is Paid.PAID
    assert z.lookup(*INSIDE, datetime(2026, 12, 23, 20))[0] is Paid.UNKNOWN
    assert z.lookup(*INSIDE, datetime(2026, 12, 23, 4))[0] is Paid.FREE_NOW


def test_radius():
    raw = tables([frame("WOENSDAG", 900, 1800)])
    assert len(build_cache(raw, TODAY, (52.40, 5.20), 10)["areas"]) == 1
    assert len(build_cache(raw, TODAY, (51.40, 5.20), 10)["areas"]) == 0


def test_holidays_only_add_paid_time():
    assert special_days(date(2026, 4, 6)) == ["2E PAASDAG", "FEESTDAG"]
    assert special_days(date(2026, 4, 27))[0] == "KONINGSDAG"
    assert special_days(date(2025, 4, 26))[0] == "KONINGSDAG"
    assert special_days(date(2026, 5, 14))[0] == "HEMELVAARTSDAG"
    z = zones(frame("VRIJDAG", 900, 1800))
    assert z.lookup(*INSIDE, datetime(2026, 12, 25, 12))[0] is Paid.PAID


def test_geometry():
    hole = "POLYGON ((0 0, 0.01 0, 0.01 0.01, 0 0.01, 0 0), (0.004 0.004, 0.006 0.004, 0.006 0.006, 0.004 0.006, 0.004 0.004))"  # noqa: E501
    rings = parse_wkt(hole)
    assert len(rings) == 2
    assert edge_distance(0.002, 0.002, rings) == 0
    assert 100 < edge_distance(0.005, 0.005, rings) < 120
    assert parse_wkt("POINT (5 52)") == []
