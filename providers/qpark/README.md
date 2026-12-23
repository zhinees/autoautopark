# Q-Park

What AutoAutoPark can and cannot do with Q-Park, as checked in December 2026.

- **Opening the app**: through the shortcut "AutoAutoPark Open Q-Park". Q-Park documents
  no link that opens its app, so none is used here.
- **Reading or controlling a session**: not possible. No public Q-Park API for parking
  sessions was found. AutoAutoPark therefore only knows "suspected" or "confirmed by you".
- **On the street**: Q-Park
  [offers its app as an alternative to EasyPark](https://www.q-park.nl/nl-nl/app/mobiel-parkeren-easypark/).
  Check in the app whether your town is covered.
- **In Q-Park garages**: number plate recognition can start and stop parking for you.
  Tap "Hier nooit meer vragen" there.

## Adding another provider

No code is needed: type the name in the settings and create the shortcut
"AutoAutoPark Open <name>". An integration with an official provider API would set the
session status `provider_confirmed` in `engine.py`.
