# Architecture

```mermaid
flowchart LR
  subgraph iPhone
    F[Driving Focus, CarPlay, Bluetooth] --> S[Apple Shortcuts]
    A[Parking app opened] --> S
    C[Companion App]
  end
  subgraph Home Assistant
    S -- autoautopark.signal --> M[manager.py]
    C -- position --> M
    G[Optional gear and lock] --> M
    M <--> E[engine.py]
    Z[Optional RDW zones] --> M
    M <--> D[(.storage)]
  end
  M -- reminder with buttons --> C
```

| Part | File | Notes |
|---|---|---|
| Event detection | Shortcuts, `manager.py` | Turns events into signals |
| Detection algorithm | `engine.py` | Pure Python, no Home Assistant, no clock |
| Sessions | `engine.py`, saved by `manager.py` | Saved after each step, before anything is sent |
| Zones and places | `manager.py`, `parking_data.py`, `zone_store.py` | The last two are optional |
| Notifications | `manager.py`, `messages.py` | Dutch and English |
| Parking provider | `const.py`, [providers](../providers/qpark/README.md) | A name and an address |
| Configuration | `config_flow.py` | Settings screens |
| Diagnostics | `sensor.py`, `diagnostics.py` | Explains decisions, without places |

No language model and no Hermes at runtime.

## Why an integration and not YAML

The first idea was a package with automations and helpers. An eight-state machine that has
to survive restarts, handle several drivers and be tested becomes unreadable in templates,
and every user would have to edit entity names. As an integration it has setup screens,
its own storage and ordinary tests. The cost is one restart when installing.

The repository therefore has `custom_components/`, which the Marketplace and HACS require,
instead of
`home-assistant/packages`. The skill contains a generated copy of the integration, because
Hermes installs only the folder of the skill. `tools/sync_skill.py` makes it and a test
checks that it is current.

## States

```mermaid
stateDiagram-v2
  unknown --> driving: drive signal
  idle --> driving: drive signal
  driving --> possible_parking: drive signal ends
  possible_parking --> driving: signal returns, or too little evidence
  possible_parking --> parked: enough evidence
  parked --> parking_suspected_active: parking app opened or confirmed
  parked --> driving: drive signal
  parking_suspected_active --> possible_departure: drive signal
  possible_departure --> parking_suspected_active: back at the same spot
  possible_departure --> departed: enough evidence
  departed --> driving: stop reminder answered
  departed --> possible_parking: drive signal ends
  parked --> idle: after 24 hours
```

`unknown` also follows when no signal comes for 12 hours while driving, or after a long
outage. A session that is probably running is kept for 72 hours instead of 24.

## Evidence

Points are added up and compared with a threshold. They are **rules of thumb, not
probabilities**. The state sensor shows them.

| Parked (60 needed) | | Driven off (70 needed) | |
|---|---|---|---|
| Stayed stopped for the waiting time | +20 | A drive signal is on | +30 |
| Per source that reported "off" | +40 | Moved beyond the distance | +50 |
| Source that can report "off" is still on | -60 | Gear in drive | +40 |
| Car locked | +20 | Moving at more than 18 km/h | +40 |
| Still moving at more than 18 km/h | -80 | No position after 10 minutes | +40 |

## Choices worth knowing

- **Doubt means a reminder.** An extra question costs a tap; a missed one costs money.
  Without a position it still asks, unless you turn that off.
- **Return to the car is not departure.** While a session may be running, positions are
  checked after 1, 3 and 7 minutes at most. If there are none, the reminder comes after 10.
- **Bluetooth without "disconnected" events is not held against you.** A source only
  counts as "still on" once it has shown that it reports "off" too.
- **A tracker state right after a restart is ignored**, because it is a restored one.
- **Each reminder belongs to a session id.** Old buttons do nothing, and each question is
  repeated three times at most. An unanswered stop reminder is repeated once, after the drive.
- **Opening the app means "suspected"**. "Confirmed by you" needs the button in Home
  Assistant. "Confirmed by provider" exists for an official API and is not used today.

## Known limits

- Signals sent while Home Assistant is unreachable are lost.
- If you ride along in someone else's car and your Driving Focus turns on, you are asked
  too. Focus based on car Bluetooth avoids this.
- Changing cars without a Bluetooth automation per car cannot be detected.
