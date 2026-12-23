#!/usr/bin/env python3
"""End-to-end check against a fresh, running Home Assistant. Standard library only.

A pretend iPhone registers with the real mobile_app integration, reports positions
over its webhook, receives pushes on a local server and taps buttons. Real iOS,
Apple Shortcuts and a real car are NOT covered. See docs/testing.md.
"""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

URL = "http://127.0.0.1:8123"
AAP = Path(__file__).resolve().parents[2] / "skills/autoautopark/scripts/aap.py"
PUSHES: list[dict] = []
STREET, FAR, HOME = (52.3700, 5.2200), (52.3900, 5.2500), (52.3500, 5.2000)


class Push(BaseHTTPRequestHandler):
    """Stands in for the push service."""

    def do_POST(self):
        PUSHES.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(201)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(
            b'{"rateLimits":{"successful":1,"errors":0,"maximum":500,"resetsAt":"2030-01-01T00:00:00.000Z"}}'
        )  # noqa: E501

    def log_message(self, *_):
        pass


def call(method, path, body=None, token=None, form=False):
    data = None
    if body is not None:
        data = (urlencode(body) if form else json.dumps(body)).encode()
    kind = "application/x-www-form-urlencoded" if form else "application/json"
    headers = {"Content-Type": kind}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urlopen(Request(URL + path, data, headers, method=method), timeout=30) as r:
            text = r.read().decode()
    except HTTPError as err:
        sys.exit(f"{method} {path}: {err.code} {err.read().decode()[:300]}")
    try:
        return json.loads(text)
    except ValueError:
        return text


def until(what, test, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := test():
            print(f"ok   {what}")
            return result
        time.sleep(0.25)
    sys.exit(f"FAIL {what}\nlast pushes: {json.dumps(PUSHES[-3:], indent=1)}")


def never(what, test, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            sys.exit(f"FAIL {what}")
        time.sleep(0.25)
    print(f"ok   {what}")


def main():
    server = HTTPServer(("127.0.0.1", 8124), Push)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    client = URL + "/"
    code = call(
        "POST",
        "/api/onboarding/users",
        {
            "client_id": client,
            "name": "Sam",
            "username": "sam",
            "password": "e2e-only-password",
            "language": "en",
        },
    )["auth_code"]
    token = call(
        "POST",
        "/auth/token",
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client,
        },
        form=True,
    )["access_token"]

    until(
        "Home Assistant is running",
        lambda: (
            (c := call("GET", "/api/config", token=token))["state"] == "RUNNING"
            and "mobile_app" in c["components"]
        ),
        120,
    )

    hook = call(
        "POST",
        "/api/mobile_app/registrations",
        {
            "device_id": "e2e",
            "app_id": "io.robbie.HomeAssistant",
            "app_name": "HA",
            "app_version": "2026.12.0",
            "device_name": "iPhone van Sam",
            "manufacturer": "Apple",
            "model": "iPhone",
            "os_name": "iOS",
            "os_version": "27.2",
            "supports_encryption": False,
            "app_data": {"push_token": "x", "push_url": "http://127.0.0.1:8124/push"},
        },
        token,
    )["webhook_id"]

    def phone(kind, data):
        call("POST", f"/api/webhook/{hook}", {"type": kind, "data": data})

    def move(place, accuracy=10):
        phone("update_location", {"gps": list(place), "gps_accuracy": accuracy})

    def states():
        return {s["entity_id"]: s for s in call("GET", "/api/states", token=token)}

    def signal(name):
        return call(
            "POST",
            "/api/services/autoautopark/signal?return_response",
            {"signal": name},
            token,
        )["service_response"]["state"]

    def tap(title):
        push = next(p for p in reversed(PUSHES) if p.get("data", {}).get("actions"))
        action = next(a for a in push["data"]["actions"] if a["title"] == title)
        phone(
            "fire_event",
            {
                "event_type": "mobile_app_notification_action",
                "event_data": {"action": action["action"]},
            },
        )

    def asked(text):
        return [p for p in PUSHES if p["message"] == text]

    move(HOME)
    tracker = until(
        "phone registered with mobile_app",
        lambda: next((e for e in states() if e.startswith("device_tracker.")), None),
    )

    base = "/api/config/config_entries"
    flow = call("POST", f"{base}/flow", {"handler": "autoautopark"}, token)
    flow = call(
        "POST",
        f"{base}/flow/{flow['flow_id']}",
        {"person": "person.sam", "device_tracker": tracker, "vehicle": "Tesla"},
        token,
    )
    assert flow["step_id"] == "phone", flow
    suggested = {
        f["name"]: f.get("description", {}).get("suggested_value")
        for f in flow["data_schema"]
    }
    assert suggested["notify_action"] == "mobile_app_iphone_van_sam", suggested
    print("ok   the right notify action is suggested")
    entry = call(
        "POST",
        f"{base}/flow/{flow['flow_id']}",
        {**suggested, "excluded_zones": ["zone.home", "zone.house"]},
        token,
    )["result"]

    options = call("POST", f"{base}/options/flow", {"handler": entry["entry_id"]}, token)
    options = call(
        "POST",
        f"{base}/options/flow/{options['flow_id']}",
        {"next_step_id": "detection"},
        token,
    )
    answers = {f["name"]: f["default"] for f in options["data_schema"]}
    call(
        "POST",
        f"{base}/options/flow/{options['flow_id']}",
        {**answers, "parking_confirm_s": 15},
        token,
    )
    state_id = until(
        "sensors exist",
        lambda: next(
            (e for e, s in states().items() if "evidence" in s["attributes"]), None
        ),
    )

    def state():
        return states()[state_id]["state"]

    print("-- arriving at home")
    assert signal("driving_focus_on") == "driving"
    assert signal("driving_focus_off") == "possible_parking"
    move(HOME)
    until("parked at home", lambda: state() == "parked", 30)
    assert not asked("Wil je parkeren starten?")
    print("ok   no question at home")

    print("-- arriving in the street, without a position at first")
    signal("driving_focus_on")
    signal("driving_focus_off")
    until("phone is asked for one position", lambda: asked("request_location_update"), 30)
    move(STREET)
    until("start question sent", lambda: asked("Wil je parkeren starten?"), 10)
    tap("Open Q-Park")
    until("session suspected", lambda: state() == "parking_suspected_active", 5)

    print("-- leaving")
    assert signal("driving_focus_on") == "possible_departure"
    never(
        "no stop reminder before moving",
        lambda: asked("Vergeet je parkeeractie niet te stoppen."),
        3,
    )
    move(FAR)
    until(
        "stop reminder sent",
        lambda: asked("Vergeet je parkeeractie niet te stoppen."),
        10,
    )
    tap("Al gestopt")
    until("back to driving", lambda: state() == "driving", 5)

    env = {**os.environ, "HASS_URL": URL, "HASS_TOKEN": token}
    for command in (["discover"], ["check"], ["signal", "driving_focus_on", "--yes"]):
        done = subprocess.run(
            [sys.executable, AAP, *command], env=env, text=True, capture_output=True
        )
        assert done.returncode == 0, done.stderr
        assert "52.3" not in done.stdout
        print(f"ok   aap.py {command[0]}")
        if command[0] != "signal":
            print("     " + done.stdout.strip().replace("\n", "\n     "))
    Path(sys.argv[1]).write_text(token) if len(sys.argv) > 1 else None
    print("ALL OK")


if __name__ == "__main__":
    main()
