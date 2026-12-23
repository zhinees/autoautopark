#!/usr/bin/env python3
"""AutoAutoPark helper: inspect, install, check and remove. Standard library only.

Reads HASS_URL and HASS_TOKEN from the environment. Commands that change something
print their plan and stop, unless --yes is given. No command prints a token, a
position or an address.
"""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DOMAIN = "autoautopark"
BUNDLED = Path(__file__).resolve().parent.parent / "assets" / DOMAIN
SIGNALS = [
    "driving_focus_on",
    "driving_focus_off",
    "vehicle_bluetooth_connected",
    "vehicle_bluetooth_disconnected",
    "carplay_connected",
    "carplay_disconnected",
    "vehicle_gear_drive",
    "vehicle_gear_park",
    "parking_app_opened",
]


def fail(text):
    """Stop with a readable message."""
    sys.exit(f"error: {text}")


def api(method, path, body=None):
    """Call the Home Assistant REST API."""
    url, token = os.environ.get("HASS_URL"), os.environ.get("HASS_TOKEN")
    if not url or not token:
        fail("set HASS_URL and HASS_TOKEN first")
    request = Request(
        f"{url.rstrip('/')}/api/{path}",
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=30) as response:
            text = response.read().decode()
            return json.loads(text) if text else None
    except HTTPError as err:
        fail(f"Home Assistant answered {err.code} to {method} {path.split('?')[0]}")
    except URLError as err:
        fail(f"cannot reach Home Assistant: {err.reason}")


def config_dir(args):
    """Check that --config-dir really is a Home Assistant folder."""
    if not args.config_dir:
        fail("--config-dir is needed: the folder that holds configuration.yaml")
    folder = Path(args.config_dir).expanduser()
    if not (folder / "configuration.yaml").is_file():
        fail(f"no configuration.yaml in {folder}")
    return folder


def version(folder):
    """Read the version of an integration folder."""
    manifest = folder / "manifest.json"
    return json.loads(manifest.read_text())["version"] if manifest.is_file() else None


def confirm(args, steps):
    """Show the plan; go on only with --yes."""
    print("Plan:")
    for step in steps:
        print(f"  - {step}")
    if not args.yes:
        print("Nothing changed. Run again with --yes after the user agrees.")
        sys.exit(0)


def discover(_args):
    """List what matters for a setup, without positions."""
    config = api("GET", "config")
    states = api("GET", "states")
    services = api("GET", "services")
    notify = next((s["services"] for s in services if s["domain"] == "notify"), {})
    users = [s for s in states if s["entity_id"].startswith("person.")]
    zones = [s for s in states if s["entity_id"].startswith("zone.")]
    result = {
        "version": config["version"],
        "time_zone": config["time_zone"],
        "remote_url_set": bool(config.get("external_url")),
        "persons": [
            {
                "entity": s["entity_id"],
                "linked_to_a_user": bool(s["attributes"].get("user_id")),
                "trackers": s["attributes"].get("device_trackers", []),
            }
            for s in users
        ],
        "zones": [
            {"entity": s["entity_id"], "name": s["attributes"].get("friendly_name")}
            for s in zones
        ],
        "phones": sorted(n for n in notify if n.startswith("mobile_app_")),
        "gear_sensors": [
            s["entity_id"] for s in states if s["entity_id"].endswith("shift_state")
        ],
        "autoautopark_loaded": any(s["domain"] == DOMAIN for s in services),
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))


def check(_args):
    """Validate a running installation."""
    problems = []
    services = {s["domain"]: s["services"] for s in api("GET", "services")}
    if DOMAIN not in services:
        fail("the integration is not loaded: install it, restart, then add it")
    entries = [
        e for e in api("GET", "config/config_entries/entry") if e["domain"] == DOMAIN
    ]
    if not entries:
        problems.append("no driver yet: Settings > Devices & services > Add integration")
    problems += [f"entry is {e['state']}" for e in entries if e["state"] != "loaded"]
    if not api("GET", "config").get("external_url"):
        problems.append(
            "no external URL in Home Assistant: the phone must reach it away from home "
            "(ignore this with Home Assistant Cloud or an always-on VPN)"
        )
    shown = 0
    for s in api("GET", "states"):
        attrs = s["attributes"]
        if s["entity_id"].startswith("sensor.") and "evidence" in attrs:
            shown += 1
            print(f"{s['entity_id']}: {s['state']} ({attrs['reason'].split(':')[0]})")
            if attrs.get("last_error"):
                problems.append(f"{s['entity_id']}: {attrs['last_error']}")
        if s["entity_id"].startswith("person.") and not attrs.get("user_id"):
            problems.append(f"{s['entity_id']} is not linked to a user (fine if unused)")
    if entries and not shown:
        problems.append("no AutoAutoPark sensors found")
    for problem in problems:
        print(f"! {problem}")
    print("OK" if not problems else f"{len(problems)} point(s) to look at")


def signal(args):
    """Send one test signal."""
    confirm(args, [f"report {args.name} to AutoAutoPark; this can cause a notification"])
    body = {"signal": args.name}
    if args.driver:
        body["driver"] = args.driver
    if args.vehicle:
        body["vehicle"] = args.vehicle
    answer = api("POST", f"services/{DOMAIN}/signal?return_response", body)
    print(answer["service_response"]["state"])


def save_copy(folder):
    """Copy the integration and its stored state to a dated folder."""
    base = folder / f"{DOMAIN}_backups"
    target = base / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target.mkdir(parents=True)
    current = folder / "custom_components" / DOMAIN
    if current.is_dir():
        shutil.copytree(
            current, target / DOMAIN, ignore=shutil.ignore_patterns("__pycache__")
        )
    storage = folder / ".storage"
    for item in storage.glob(f"{DOMAIN}.*") if storage.is_dir() else []:
        shutil.copy2(item, target / item.name)
    return target


def backup(args):
    """Save a copy now."""
    folder = config_dir(args)
    confirm(args, [f"copy AutoAutoPark and its state to {folder / f'{DOMAIN}_backups'}"])
    print(f"saved to {save_copy(folder)}")


def replace(source, target):
    """Swap a folder in one rename, so a failed copy leaves the old one in place."""
    fresh = target.with_name(f".{target.name}.new")
    old = target.with_name(f".{target.name}.old")
    for leftover in (fresh, old):
        if leftover.exists():
            shutil.rmtree(leftover)
    target.parent.mkdir(exist_ok=True)
    shutil.copytree(source, fresh, ignore=shutil.ignore_patterns("__pycache__"))
    if target.exists():
        target.rename(old)
    fresh.rename(target)
    if old.exists():
        shutil.rmtree(old)


def install(args):
    """Install or update from the copy in this skill."""
    folder = config_dir(args)
    target = folder / "custom_components" / DOMAIN
    old, new = version(target), version(BUNDLED)
    if not new:
        fail("this skill has no bundled integration; run tools/sync_skill.py")
    confirm(
        args,
        [
            f"back up version {old}" if old else "nothing to back up",
            f"write version {new} to {target}",
            "restart Home Assistant yourself afterwards; this script does not",
        ],
    )
    if old:
        print(f"backup: {save_copy(folder)}")
    replace(BUNDLED, target)
    print(f"installed {version(target)}. Now restart Home Assistant.")


def rollback(args):
    """Put the last backup of the integration back."""
    folder = config_dir(args)
    copies = sorted((folder / f"{DOMAIN}_backups").glob(f"*/{DOMAIN}"))
    if not copies:
        fail("no backup found")
    source = copies[-1]
    confirm(
        args,
        [
            f"restore version {version(source)} from {source.parent.name}",
            "keep the current settings and saved places",
            "restart Home Assistant yourself afterwards",
        ],
    )
    replace(source, folder / "custom_components" / DOMAIN)
    print("restored. Now restart Home Assistant.")


def uninstall(args):
    """Remove drivers, stored state and files. Other integrations are untouched."""
    folder = config_dir(args)
    entries = [
        e for e in api("GET", "config/config_entries/entry") if e["domain"] == DOMAIN
    ]
    target = folder / "custom_components" / DOMAIN
    confirm(
        args,
        [
            "back up first",
            f"remove {len(entries)} driver(s) from Home Assistant",
            f"delete {target}",
            f"delete {folder / '.storage' / f'{DOMAIN}.*'}",
            "restart Home Assistant yourself afterwards",
        ],
    )
    print(f"backup: {save_copy(folder)}")
    for entry in entries:
        api("DELETE", f"config/config_entries/entry/{entry['entry_id']}")
    if target.is_dir():
        shutil.rmtree(target)
    for item in (folder / ".storage").glob(f"{DOMAIN}.*"):
        item.unlink()
    print("removed. Delete the shortcuts and automations on the iPhone by hand.")


def main():
    """Parse arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")
    for function in (
        discover, check, signal, backup, install, rollback, uninstall,
    ):  # fmt: skip
        sub = commands.add_parser(
            function.__name__, help=function.__doc__.splitlines()[0]
        )
        sub.set_defaults(run=function)
        if function is signal:
            sub.add_argument("name", choices=SIGNALS)
            sub.add_argument("--driver", help="person entity")
            sub.add_argument("--vehicle")
        elif function in (backup, install, rollback, uninstall):
            sub.add_argument("--config-dir", help="folder with configuration.yaml")
        if function not in (discover, check):
            sub.add_argument("--yes", action="store_true", help="really do it")
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
