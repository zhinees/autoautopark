# Troubleshooting

Open the AutoAutoPark state sensor and read `reason`, `evidence` and `last_error`.

| Symptom | Likely cause | What to do |
|---|---|---|
| State stays `unknown` | No signal arrives | Run the shortcut by hand. If that works, check that the automation says Run Immediately. |
| Shortcut: no driver matches | Phone uses another user | Link the person to the user that is signed in on the phone. |
| Shortcut: several vehicles match | More than one car | Add `"vehicle": "Name"` to the action data. |
| Shortcut cannot connect | Home Assistant is not reachable away from home | Test with Wi-Fi off. Set up Home Assistant Cloud, a VPN or another secure connection. |
| Running a shortcut by hand works, its automation does nothing | The automation opens the shortcut instead of running it | Replace "Open Shortcut" with **Run Shortcut** ("Voer opdracht uit" in Dutch). |
| State is right, no notification | Focus or notification settings | Allow time-sensitive notifications and critical alerts for Home Assistant under Settings > Notifications. Press Test notification, with and without Driving Focus. |
| `last_error` names a notify action | Phone was renamed or replaced | Configure > Phone, and pick the action again. |
| Button does not open the app | Shortcut name differs | The name must be exactly "AutoAutoPark Open" plus the app name in the settings. |
| First tap asks for permission | Safety question of the Companion App | Choose Always Open once. |
| Asked at home | Zone not excluded, or too small | Configure > Phone: add the zone. Houses can have two zones. |
| Asked in a traffic jam | Driving Focus follows motion | Set Driving Focus to start with car Bluetooth, or raise the waiting time. |
| `location unknown` in the reason | No position came in time | See the location steps in `iphone.md`. |
| Stop reminder comes late | iOS delivered the position late | Expected at times: without a position it comes after 10 minutes. |
| Wrong place skipped forever | "Never ask here again" | Configure > Places where I am never asked. |

For a report: Settings > Devices & services > AutoAutoPark > three dots > Download
diagnostics. For more detail, first switch on "Keep the last 50 events in memory".
