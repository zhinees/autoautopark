# Privacy and security

| Data | Where | How long |
|---|---|---|
| Parking spot of the current session | `.storage/autoautopark.*` in Home Assistant | Until you drive off; at most 24 hours, or 72 if a session may be running or paid hours may still start |
| Session after departure | Same | Until you answer; at most 4 hours |
| Places under "Never ask here again" | Same | Until you remove them |
| State history (parked, driving) | Home Assistant recorder | Your recorder setting; without places |
| Last 50 events, if switched on | Memory only | Until a restart |

- Routes are never stored.
- Sensors, logs and diagnostics contain no coordinates. Sensor attributes can contain the
  name of an excluded zone; the diagnostics download removes it.
- The Companion App itself puts your phone's position in Home Assistant's history. That
  is separate from AutoAutoPark. You can exclude the tracker in the recorder settings.
- **Notifications travel through Home Assistant's and Apple's push services**, as all
  Companion App notifications do. They say that you parked, but not where.
- Parking zones are downloaded as whole tables, so the RDW cannot see where you are.
- Nothing is sent to the makers of AutoAutoPark, and there is no telemetry.
- There are no webhooks or public addresses. Signals need a signed-in Home Assistant
  user, and users without administrator rights can only signal for themselves.
- Backups made by the helper script contain saved places. Delete them when done.
