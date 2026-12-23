# Installing the files

Pick one way. All need a restart of Home Assistant afterwards.

1. **Config folder reachable from this machine** (Samba share, SSH mount, Container):
   `aap.py install --config-dir DIR`. On macOS a Samba share is usually `/Volumes/config`.
2. **Marketplace** (Home Assistant 2026.11 and later): the user connects GitHub once under
   Settings > Devices & services > Marketplace > Reconfigure, then Settings > Marketplace >
   Add from link > `zhinees/autoautopark`, and Install. On 2026.10 use **HACS**: add it as
   a custom repository of type Integration and download it. Either one handles updates, so
   do not use `install` or `rollback` as well.
3. **By hand**: copy the folder `assets/autoautopark` of this skill to
   `custom_components/autoautopark` in the config folder, with the Studio Code Server or
   File editor add-on.

`configuration.yaml` is never changed. Check that the result is
`custom_components/autoautopark/manifest.json`, without an extra folder in between.

## Undo

- `aap.py rollback` puts the previous version back.
- `aap.py uninstall` removes the drivers, the files and the stored state.
- Backups stay in `autoautopark_backups` in the config folder. They contain saved places,
  so delete them when they are no longer needed.
