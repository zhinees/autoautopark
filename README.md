# AutoAutoPark

Reminds you to start paid parking when you park, and to stop it when you drive off.

AutoAutoPark is a Home Assistant integration that works with an iPhone, Apple Shortcuts
and the Home Assistant Companion App. It needs no extra app, no car API, no subscription
and no constant GPS tracking. The default parking app is Q-Park in the Netherlands, and
any other app works too.

It only reminds. **It never starts, stops or pays for parking, and it cannot see whether
a parking session is really running.**

> Status: 0.1.1, first version. Tested with simulated trips and a pretend phone, not yet
> on the road. See [docs/testing.md](docs/testing.md).

## What it does

**You park.** About 90 seconds after driving ends:

> **AutoAutoPark**: Wil je parkeren starten?
> `Open Q-Park` `Al gestart` `Niet nodig` `Vandaag niet meer` `Hier nooit meer vragen`

No answer? It asks again every 10 minutes, three times at most.

**You drive off** after opening your parking app:

> **AutoAutoPark**: Vergeet je parkeeractie niet te stoppen.
> `Open Q-Park` `Al gestopt` `Herinner mij later`

It stays quiet at home, at traffic lights, when you drop someone off, and when you only
fetch something from the car. Messages are in Dutch or English.

## What you need

- Home Assistant 2026.10 or later, **reachable from your phone when you are away from
  home** (Home Assistant Cloud, VPN or your own secure connection)
- An iPhone with iOS 17 or later, and the Companion App signed in as your own user
- Car Bluetooth or CarPlay, so that the iPhone knows when you drive

## Install

1. Copy `custom_components/autoautopark` to your Home Assistant config folder, or add this
   repository to the Marketplace (HACS before 2026.11). Restart Home Assistant.
2. Settings > Devices & services > **Add integration** > AutoAutoPark.
3. Follow [the iPhone steps](apple-shortcuts/README.md).

Details, updating and removing: [docs/installation.md](docs/installation.md). With Hermes
Agent, the [autoautopark skill](skills/autoautopark/SKILL.md) guides you through it.

## Documentation

| | |
|---|---|
| [Installation](docs/installation.md) | Install, update, roll back, remove |
| [Configuration](docs/configuration.md) | All settings, more drivers and cars, other apps |
| [Architecture](docs/architecture.md) | How decisions are made, and why it is built this way |
| [Parking zones](parking-data/README.md) | Optional: skip the question where parking is free |
| [Battery](docs/battery.md) | What uses power, and how to measure it |
| [Privacy](docs/privacy.md) | What is stored, where, and for how long |
| [Testing](docs/testing.md) | What has and has not been tested |
| [Troubleshooting](skills/autoautopark/references/troubleshooting.md) | When it does not work |

## License

[MIT](LICENSE). Not affiliated with Q-Park, Apple, Tesla or Home Assistant.
