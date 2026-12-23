#!/usr/bin/env python3
"""Download the real RDW tables and check that the zone module understands them.

Needs an internet connection; prints totals only. Nothing is stored.
"""

from datetime import datetime
import importlib.util
import json
from pathlib import Path
import sys
import types
from urllib.parse import urlencode
from urllib.request import urlopen

SOURCE = Path(__file__).resolve().parent.parent / "custom_components/autoautopark"
# (name, latitude, longitude): public squares, only used on this computer.
PLACES = [
    ("Amsterdam, Dam", 52.3731, 4.8926),
    ("Utrecht, Neude", 52.0930, 5.1186),
    ("Rotterdam, Coolsingel", 51.9225, 4.4792),
    ("Almere, Stadhuisplein", 52.3702, 5.2186),
    ("Markermeer, open water", 52.5500, 5.2300),
]


def load(name):
    """Import a module of the integration without Home Assistant."""
    spec = importlib.util.spec_from_file_location(f"aap.{name}", SOURCE / f"{name}.py")
    module = sys.modules[f"aap.{name}"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fetch(base, dataset, columns, page=50000):
    """Download one table."""
    rows = []
    while True:
        query = {
            "$select": columns,
            "$order": ":id",
            "$limit": page,
            "$offset": len(rows),
        }
        with urlopen(
            f"{base}/{dataset}.json?{urlencode(query)}", timeout=180
        ) as response:
            part = json.load(response)
        rows += part
        if len(part) < page:
            return rows


def main():
    """Run the check."""
    sys.modules["aap"] = types.ModuleType("aap")
    sys.modules["aap"].__path__ = [str(SOURCE)]
    load("engine")
    data = load("parking_data")
    raw = {}
    for name, (dataset, columns) in data.DATASETS.items():
        raw[name] = fetch(data.BASE_URL, dataset, columns)
        print(f"{name}: {len(raw[name])} rows")
    now = datetime.now()
    cache = data.build_cache(raw, now.date())
    areas = cache["areas"]
    ruled = sum(1 for a in areas if a["frames"])
    managers = len({a["id"].split("_")[0] for a in areas})
    print(f"paid areas: {len(areas)}, with paid hours: {ruled}, managers: {managers}")
    print(f"cache size: {len(json.dumps(cache)) / 1e6:.1f} MB for the whole country")
    zones = data.ParkingZones(cache)
    for name, lat, lon in PLACES:
        noon = zones.lookup(lat, lon, 20, now.replace(hour=12))[0]
        night = zones.lookup(lat, lon, 20, now.replace(hour=4))[0]
        print(f"{name}: {noon} at noon, {night} at 4:00")


if __name__ == "__main__":
    main()
