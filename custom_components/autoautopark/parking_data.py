"""Optional paid parking zones from the Dutch RDW open data (CC0).

Pure Python: turns the raw RDW tables into a compact cache and answers one question,
"is paid parking in force here now?". It never returns tariffs, and callers must not
show zone codes: neither is verified against the sign in the street.

When in doubt it answers PAID or UNKNOWN, so bad data costs a needless reminder and
not a missed one.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import math
import re
from typing import Any

from .engine import Paid

BASE_URL = "https://opendata.rdw.nl/resource"
# table -> (dataset id, columns). Ids verified on opendata.rdw.nl, December 2026.
DATASETS: dict[str, tuple[str, str]] = {
    "usage": ("qidm-7mkf", "areamanagerid,usageid,usageiddesc"),
    "area": ("mz4f-59fw", "areamanagerid,areaid,usageid"),
    "geometry": (
        "nsk3-v9n7",
        "areamanagerid,areaid,startdatearea,enddatearea,areageometryastext",
    ),
    "area_regulation": (
        "qtex-qwd8",
        "areamanagerid,areaid,regulationid,startdatearearegulation,enddatearearegulation",
    ),
    "time_frame": (
        "ixf8-gtwq",
        "areamanagerid,regulationid,startdatetimeframe,enddatetimeframe,daytimeframe,"
        "starttimetimeframe,endtimetimeframe,claimrightpossible,farecalculationcode",
    ),
}
CACHE_VERSION = 1
DAYS = [
    "MAANDAG",
    "DINSDAG",
    "WOENSDAG",
    "DONDERDAG",
    "VRIJDAG",
    "ZATERDAG",
    "ZONDAG",
]
# Paid parking that starts this soon after arrival still deserves a reminder.
LOOKAHEAD = timedelta(minutes=60)
HOLIDAYS = {
    "NIEUWJAARSDAG",
    "1E PAASDAG",
    "2E PAASDAG",
    "KONINGSDAG",
    "HEMELVAARTSDAG",
    "1E PINKSTERDAG",
    "2E PINKSTERDAG",
    "1E KERSTDAG",
    "2E KERSTDAG",
    "FEESTDAG",
}
UNDERSTOOD = {*DAYS, *HOLIDAYS, "KOOPZONDAG", "KOOPAVOND"}
COVERED_M = 2000
_RINGS = re.compile(r"\(([^()]+)\)")

Point = tuple[float, float]


def _ymd(value: Any) -> str:
    """Normalise 20140101000000 and 2014-01-01T00:00:00.000 to 20140101."""
    return re.sub(r"\D", "", str(value or ""))[:8]


def _valid(row: dict[str, Any], start: str, end: str, today: str) -> bool:
    return _ymd(row.get(start)) <= today and (_ymd(row.get(end)) or "99999999") >= today


def parse_wkt(text: str) -> list[list[Point]]:
    """Return every ring of a POLYGON or MULTIPOLYGON as (lon, lat) points."""
    if not text or "POLYGON" not in text.upper():
        return []
    rings = []
    for ring in _RINGS.findall(text):
        points = [
            (round(float(x), 6), round(float(y), 6))
            for x, y, *_ in (pair.split() for pair in ring.split(","))
        ]
        if len(points) >= 4:
            rings.append(points)
    return rings


def _offset_m(lat: float, lon: float, point: Point) -> Point:
    return (
        (point[0] - lon) * 111320 * math.cos(math.radians(lat)),
        (point[1] - lat) * 110540,
    )


def edge_distance(lat: float, lon: float, rings: list[list[Point]]) -> float:
    """Distance in metres to the shape: 0 inside, using the even-odd rule for holes."""
    inside, best = False, math.inf
    for ring in rings:
        pts = [_offset_m(lat, lon, p) for p in ring]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1], strict=True):
            if (y1 > 0) != (y2 > 0) and x1 - y1 * (x2 - x1) / (y2 - y1) > 0:
                inside = not inside
            dx, dy = x2 - x1, y2 - y1
            length = dx * dx + dy * dy
            t = 0 if not length else max(0, min(1, -(x1 * dx + y1 * dy) / length))
            best = min(best, math.hypot(x1 + t * dx, y1 + t * dy))
    return 0 if inside else best


def build_cache(
    raw: dict[str, list[dict[str, Any]]],
    today: date,
    centre: tuple[float, float] | None = None,
    radius_km: float = 40,
) -> dict[str, Any]:
    """Join the raw tables into a small list of paid areas around centre."""
    day = today.strftime("%Y%m%d")
    paid_usage = {
        (str(r["areamanagerid"]), r["usageid"])
        for r in raw["usage"]
        if r.get("usageid") and "betaald parkeren" in (r.get("usageiddesc") or "").lower()
    }
    paid_areas = {
        (str(r["areamanagerid"]), r["areaid"])
        for r in raw["area"]
        if r.get("areaid")
        and (
            (str(r["areamanagerid"]), r.get("usageid")) in paid_usage
            or r.get("usageid") == "BETAALDP"
        )
    }
    frames: dict[tuple[str, str], dict[str, list[list[int]]]] = {}
    for r in raw["time_frame"]:
        if (
            r.get("claimrightpossible") != "J"
            or not r.get("farecalculationcode")
            or not _valid(r, "startdatetimeframe", "enddatetimeframe", day)
        ):
            continue
        days = frames.setdefault((str(r["areamanagerid"]), r["regulationid"]), {})
        span = [
            int(r.get("starttimetimeframe") or 0),
            int(r.get("endtimetimeframe") or 2400),
        ]
        spans = days.setdefault(str(r.get("daytimeframe", "")).upper(), [])
        if span not in spans:
            spans.append(span)
    regulations: dict[tuple[str, str], list[str]] = {}
    for r in raw["area_regulation"]:
        if r.get("areaid") and _valid(
            r, "startdatearearegulation", "enddatearearegulation", day
        ):
            regulations.setdefault((str(r["areamanagerid"]), r["areaid"]), []).append(
                r.get("regulationid", "")
            )

    areas = []
    for r in raw["geometry"]:
        key = (str(r.get("areamanagerid")), r.get("areaid", ""))
        if key not in paid_areas or not _valid(r, "startdatearea", "enddatearea", day):
            continue
        try:
            rings = parse_wkt(r.get("areageometryastext", ""))
        except ValueError:
            continue
        if not rings:
            continue
        lons = [p[0] for ring in rings for p in ring]
        lats = [p[1] for ring in rings for p in ring]
        bbox = [min(lons), min(lats), max(lons), max(lats)]
        if centre:
            near_lat = min(max(centre[0], bbox[1]), bbox[3])
            near_lon = min(max(centre[1], bbox[0]), bbox[2])
            dx, dy = _offset_m(centre[0], centre[1], (near_lon, near_lat))
            if math.hypot(dx, dy) > radius_km * 1000:
                continue
        merged: dict[str, list[list[int]]] = {}
        for regulation in regulations.get(key, []):
            for name, spans in frames.get((key[0], regulation), {}).items():
                merged.setdefault(name, []).extend(
                    s for s in spans if s not in merged.get(name, [])
                )
        areas.append(
            {"id": f"{key[0]}_{key[1]}", "bbox": bbox, "rings": rings, "frames": merged}
        )
    return {"version": CACHE_VERSION, "date": today.isoformat(), "areas": areas}


def _easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(year, f // 31, f % 31 + 1)


def special_days(day: date) -> list[str]:
    """RDW names of Dutch public holidays on this date."""
    easter = _easter(day.year)
    kings_day = date(day.year, 4, 27)
    if kings_day.weekday() == 6:
        kings_day -= timedelta(days=1)
    names = {
        date(day.year, 1, 1): "NIEUWJAARSDAG",
        easter: "1E PAASDAG",
        easter + timedelta(days=1): "2E PAASDAG",
        kings_day: "KONINGSDAG",
        easter + timedelta(days=39): "HEMELVAARTSDAG",
        easter + timedelta(days=49): "1E PINKSTERDAG",
        easter + timedelta(days=50): "2E PINKSTERDAG",
        date(day.year, 12, 25): "1E KERSTDAG",
        date(day.year, 12, 26): "2E KERSTDAG",
    }
    return [names[day], "FEESTDAG"] if day in names else []


def _frames_for(frames: dict[str, list[list[int]]], day: date) -> list[list[int]]:
    """Time frames for a date. Uncertain special days are added, never subtracted."""
    spans = list(frames.get(DAYS[day.weekday()], []))
    for name in special_days(day):
        spans += frames.get(name, [])
    if day.weekday() == 6:
        spans += frames.get("KOOPZONDAG", [])  # Which Sundays differs per town.
    spans += frames.get("KOOPAVOND", [])
    return spans


def _overlaps(spans: list[list[int]], day: date, start: datetime) -> bool:
    """Whether a time frame on this day is open between start and the lookahead."""
    base = datetime.combine(day, datetime.min.time(), start.tzinfo)
    for a, b in spans:
        opens = base + timedelta(hours=a // 100, minutes=a % 100)
        closes = base + timedelta(hours=b // 100, minutes=b % 100)
        if opens < start + LOOKAHEAD and closes > start:
            return True
    return False


def _verdict(frames: dict[str, list[list[int]]], start: datetime) -> Paid:
    days = {start.date(), (start + LOOKAHEAD).date()}
    if any(_overlaps(_frames_for(frames, day), day, start) for day in days):
        return Paid.PAID
    # Towns also use names such as VOETBAL1800, 31 DECEMBER and typing errors. It is not
    # known when those apply, so never call the place free during such a frame.
    odd = [
        span for name, spans in frames.items() if name not in UNDERSTOOD for span in spans
    ]
    if not frames or any(_overlaps(odd, day, start) for day in days):
        return Paid.UNKNOWN
    return Paid.FREE_NOW


class ParkingZones:
    """Lookup in a built cache."""

    def __init__(self, cache: dict[str, Any]) -> None:
        """Initialise."""
        self.date: str = cache["date"]
        self._areas: list[dict[str, Any]] = cache["areas"]

    def __len__(self) -> int:
        """Number of paid areas."""
        return len(self._areas)

    def _near(self, lat: float, lon: float, metres: float) -> list[tuple[float, dict]]:
        dlat = metres / 110540
        dlon = metres / (111320 * math.cos(math.radians(lat)))
        found = []
        for area in self._areas:
            west, south, east, north = area["bbox"]
            if (
                west - dlon <= lon <= east + dlon
                and south - dlat <= lat <= north + dlat
                and (gap := edge_distance(lat, lon, area["rings"])) <= metres
            ):
                found.append((gap, area))
        return sorted(found, key=lambda item: item[0])

    def lookup(
        self, lat: float, lon: float, accuracy: float | None, now: datetime
    ) -> tuple[Paid, str | None]:
        """Say whether paid parking is in force. now must be local Dutch time."""
        margin = min(max(accuracy or 50, 25), 150)
        hits = self._near(lat, lon, margin)
        if not hits:
            covered = bool(self._near(lat, lon, COVERED_M))
            return (Paid.NOT_IN_ZONE if covered else Paid.UNKNOWN), None
        zone = hits[0][1]["id"]
        verdicts = {_verdict(area["frames"], now) for _, area in hits}
        for verdict in (Paid.PAID, Paid.UNKNOWN):
            if verdict in verdicts:
                return verdict, zone
        return Paid.FREE_NOW, zone
