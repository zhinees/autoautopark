# Configuration

Settings > Devices & services > AutoAutoPark > **Configure**. Nothing is set in YAML.

## Phone, language and parking app

- **Notification action**: the phone that gets the reminders.
- **Stop reminder as a critical alert**: on by default. It sounds at half volume, also in
  silent mode, because the Driving Focus holds back other notifications. Start reminders
  are never critical.
- **Parking app**: pick one or type any name. The button starts the shortcut
  "AutoAutoPark Open <name>", so create a shortcut with that exact name.
- **Custom address**: opens a link instead of a shortcut. Leave empty for Q-Park, which
  does not document a link for its app. On Android you can use `app://` plus the package
  name of the app; this is untested.
- **Never ask in these zones**: home, work and other places where you never pay.

## Detection

| Setting | Default | Meaning |
|---|---|---|
| Wait before asking | 90 s | Longer means fewer wrong questions, but a later reminder |
| Distance that counts as driven off | 150 m | On top of the inaccuracy of the position |
| Points for parked / driven off | 60 / 70 | See [architecture](architecture.md) |
| How often to repeat an unanswered question | 3 | 0 turns repeating off |
| Time between repeats | 600 s | Stops when you answer, drive off, or paid hours end |
| Delay of "Remind me later" | 600 s | |
| Also ask when the location is unknown | on | Off means silence when GPS fails |
| Stop reminder even if the start question was not answered | off | Always happens in a zone that the RDW data calls paid |
| Hold the stop reminder until the drive ends | off | Quieter while driving, but parking keeps costing money meanwhile |
| Keep the last 50 events in memory | off | For diagnostics. Holds no places, and is gone after a restart |

## The answers

| Button | Effect |
|---|---|
| Open Q-Park | Opens the app. You get a stop reminder. |
| Al gestart | You started some other way. You get a stop reminder. |
| Niet nodig | Quiet for this stop |
| Vandaag niet meer | No start questions until midnight. Stop reminders go on. "Ask again today" in Home Assistant undoes it. |
| Hier nooit meer vragen | Never asks within 150 m of this place |

## Car sensors (optional)

- **Gear**: a sensor with `P`, `R`, `N`, `D`, such as `shift_state` of the Tesla Fleet
  integration. That sensor is disabled by default in Home Assistant, so enable it first.
  Drive then confirms a departure at once, without a position.
- **Door lock**: a locked car adds to the evidence that you parked.

AutoAutoPark only listens to these and never wakes the car. Tesla data can be minutes old
or missing while the car sleeps, so these are an extra and never a requirement.

For other cars, use the blueprint
[vehicle_signal.yaml](../home-assistant/blueprints/automation/autoautopark/vehicle_signal.yaml).

## More drivers and more cars

Add the integration again for each combination of driver and car. Each has its own
session, settings and saved places. Users without administrator rights can only send
signals for themselves.

With several cars, every shortcut must name the car: `{"signal": "...", "vehicle":
"Tesla"}`.

## The signal action

`autoautopark.signal` is a normal Home Assistant action, so anything can send signals: an
NFC tag, Android Automotive, or an ignition sensor. Values: `driving_focus_on`,
`driving_focus_off`, `vehicle_bluetooth_connected`, `vehicle_bluetooth_disconnected`,
`carplay_connected`, `carplay_disconnected`, `vehicle_gear_drive`, `vehicle_gear_park`,
`parking_app_opened`.
