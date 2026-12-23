---
name: autoautopark
description: Set up and maintain Home Assistant parking reminders.
version: 0.1.1
author: AutoAutoPark contributors
license: MIT
platforms: [macos, linux]
metadata:
  hermes:
    tags: [Smart-Home, Home-Assistant, Parking, iOS]
    category: smart-home
    config:
      - key: autoautopark.config_dir
        description: Folder that holds Home Assistant's configuration.yaml, if this machine can reach it
        default: ""
        prompt: Home Assistant config folder (empty if not reachable)
required_environment_variables:
  - name: HASS_URL
    prompt: Home Assistant address
    help: For example http://homeassistant.local:8123
    required_for: discovery and checks
  - name: HASS_TOKEN
    prompt: Home Assistant long-lived access token
    help: Home Assistant > your profile > Security > Long-lived access tokens
    required_for: discovery and checks
---

# AutoAutoPark Skill

Installs, configures, checks, updates and removes AutoAutoPark, a Home Assistant
integration that reminds a driver to start and stop paid parking. The reminders run in
Home Assistant and on the phone. This skill is never needed at runtime and never starts,
stops or pays for parking.

## When to Use

- "Install AutoAutoPark", "add my partner", "add a car", "switch to another parking app"
- "I got no parking reminder" or "it asks at the wrong place"
- Updating, backing up, rolling back or removing AutoAutoPark

Do not use it to start or stop parking, or to look up rates.

## Prerequisites

- Home Assistant 2026.10 or later, reachable from the phone when away from home
- The Companion App on the phone, signed in as the driver's own Home Assistant user
- `HASS_URL` and `HASS_TOKEN` of an administrator, for discovery and checks
- For installing files: the config folder on this machine, or the Marketplace
  (HACS before 2026.11)

If another skill or rule on this machine says who may change Home Assistant, follow it:
do the read-only steps here and hand over the rest.

## How to Run

Use the `terminal` tool:

    python3 ${HERMES_SKILL_DIR}/scripts/aap.py <command>

Commands that change something only print a plan. Show the plan to the user, and add
`--yes` only after they agree to it.

## Quick Reference

| Goal | Command |
|---|---|
| See persons, phones, zones | `discover` |
| Validate and diagnose | `check` |
| Send a test signal | `signal driving_focus_on --driver person.x --vehicle Name` |
| Save a copy | `backup --config-dir DIR` |
| Install or update | `install --config-dir DIR` |
| Undo the last update | `rollback --config-dir DIR` |
| Remove everything | `uninstall --config-dir DIR` |

## Procedure

### Install

1. Run `discover`. Note which person is linked to a user, which phone is theirs, and
   every zone where they never pay. Homes can have more than one zone, and a zone's name
   can differ from `home`. Report problems before going on.
2. Ask which zones to exclude, which parking app they use, and the name of the car.
3. Ask whether a Home Assistant backup exists from today. If not, have them make one.
4. Run `install`, show the plan, get a yes, run it with `--yes`. Without a config folder,
   use the Marketplace as described in `references/install.md`.
5. Ask the user to restart Home Assistant at a moment that suits them.
6. The user adds the integration: Settings > Devices & services > Add integration >
   AutoAutoPark. Give them the answers from steps 1 and 2.
7. Guide them through the iPhone steps in `references/iphone.md`, one at a time.
8. Verify as described below.

### Add a user or a vehicle

Add the integration once more. One entry is one driver with one vehicle. With several
vehicles, each shortcut must send `"vehicle": "Name"`. See `references/iphone.md`.

### Change the parking app

Settings > Devices & services > AutoAutoPark > Configure > Phone, language and parking
app. Then create the shortcut "AutoAutoPark Open <app name>" with the same spelling.

### Diagnose

Run `check`, then read `references/troubleshooting.md`. The state sensor's `reason` and
`evidence` attributes explain the last decision. Diagnostics from the integration page
have places and names removed.

### Update, back up, roll back, remove

Get the new skill version first, then run `install`; it backs up before it writes. The
other commands are in the table. After `uninstall` the user deletes the shortcuts and
automations on the iPhone by hand.

## Pitfalls

- A phone signed in with a shared account gives "no driver matches". Each driver needs
  their own Home Assistant user, linked to their person.
- Opening the parking app proves nothing about a parking session. Never tell the user
  that parking has started or stopped.
- Scores are points from rules. Never present them as a chance or percentage.
- Never state a rate or zone code from the RDW data.
- `restart` is never done by the script. Do not restart Home Assistant unasked.
- Never print the token, or paste positions and addresses into the chat.

## Verification

1. `check` prints OK, or only points the user accepts.
2. The "Test notification" button in Home Assistant reaches the phone.
3. Running "AutoAutoPark Departure" on the phone by hand turns the state sensor to
   `driving`. Running "AutoAutoPark Arrival" at home turns it to `parked`, without a
   question, about 90 seconds later.
4. Say plainly that a real drive is the only full test, and what to look for in it.
