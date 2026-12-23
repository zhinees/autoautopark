# Installation

Take about half an hour. Make a Home Assistant backup first: Settings > System >
Backups.

## 1. Check three things

- Each driver has their own Home Assistant user, linked to their person (Settings >
  People), and the Companion App is signed in as that user. This is how AutoAutoPark
  knows whose phone is calling.
- The Companion App works with Wi-Fi switched off.
- You know which zones are home. Some houses have two zones, or one with another name.

## 2. Add the files

**Marketplace** (Home Assistant 2026.11 and later, formerly HACS):

1. Connect GitHub once: Settings > Devices & services > Marketplace > three dots >
   Reconfigure. Custom repositories need this.
2. Settings > Marketplace > **Add from link** > `zhinees/autoautopark` > Add.
3. Open AutoAutoPark and select **Install**.

**HACS** (Home Assistant 2026.10): three dots > Custom repositories > add
`https://github.com/zhinees/autoautopark` as Integration > download AutoAutoPark.

**By hand**: copy `custom_components/autoautopark` to the same path in your config
folder, for example with the Samba or Studio Code Server add-on. You should end up with
`/config/custom_components/autoautopark/manifest.json`.

**With the helper script**, if the config folder is mounted on your computer:

    python3 skills/autoautopark/scripts/aap.py install --config-dir /Volumes/config

It shows a plan. Add `--yes` to carry it out.

Then restart Home Assistant. `configuration.yaml` does not change.

## 3. Add yourself

Settings > Devices & services > Add integration > AutoAutoPark. Choose your person, the
location of your phone, a name for the car, the notification action of your phone, and
every zone where you never pay. Press **Test notification** on the new device.

## 4. Set up the iPhone

Follow [apple-shortcuts/README.md](../apple-shortcuts/README.md), including the test at
home.

## With Hermes Agent

    hermes skills tap add zhinees/autoautopark
    hermes skills install zhinees/autoautopark/skills/autoautopark

Or copy `skills/autoautopark` to `~/.hermes/skills/smart-home/autoautopark`. Then ask: "Install AutoAutoPark". The skill holds a full copy of the integration.

## Update

Through the Marketplace or HACS, or run `aap.py install` from the new version, which backs up first. Then
restart. Settings, sessions and saved places are kept.

## Roll back

- Marketplace: restore a backup. HACS: three dots > Redownload > pick the older version,
  then restart.
- Script: `aap.py rollback --config-dir DIR --yes`. Restart.
- Last resort: restore the Home Assistant backup from step 0.

To pause without removing anything, disable the entry under Devices & services, or switch
off the automations on the iPhone.

## Remove

1. Delete the AutoAutoPark entries under Devices & services. This also deletes the stored
   state and saved places.
2. Delete `custom_components/autoautopark` and restart. `aap.py uninstall` does steps 1
   and 2.
3. If you used parking zones, delete `.storage/autoautopark.parking_data`.
4. On the iPhone, delete the automations and shortcuts named AutoAutoPark.
