# Apple Shortcuts

The iPhone tells Home Assistant three things: driving started, driving ended, and the
parking app was opened. iOS sends these the moment they happen, so nothing runs in
between.

You need iOS 17 or later and about ten minutes. Button names can differ a little per iOS
version. These steps follow the documentation and source code of Apple and Home
Assistant; they have not been confirmed on every iOS version.

## What can be shared

| Part | Shareable |
|---|---|
| The four shortcuts | Yes, with an iCloud link. Each user must pick their own server and action again. |
| The personal automations | **No.** iOS has no way to share them; everyone makes them by hand. |
| Driving Focus and notification settings | No |

There are no ready-made shortcut files here, because a shortcut stores the maker's
server.

## Before you start

1. In the Companion App: Settings > your server > **Location sent**: Exact.
2. iOS Settings > Apps > Home Assistant > Location: **Always**, with **Precise Location**.
3. iOS Settings > Focus > Driving > While Driving > Activate: **When Connected to Car
   Bluetooth**. This is the most important setting. With "Automatically", iOS follows
   motion and can stop in traffic.
4. iOS Settings > Notifications > Home Assistant: switch on **Allow Notifications**,
   **Time Sensitive Notifications** and **Critical Alerts**. The Driving Focus itself has
   no list of allowed apps on recent iOS versions, and held back a time-sensitive
   notification on iOS 27.2. The stop reminder is therefore a critical alert.
5. Switch off Wi-Fi and open the Companion App. If it does not connect, the phone cannot
   reach Home Assistant from the street. Fix that first; nothing works without it.

## 1. The shortcuts

In Shortcuts, tap **+** and search for "Home Assistant" when adding an action. Use
**Perform action**, not the older "Call Service (Deprecated)".

### AutoAutoPark Arrival

1. **Perform action** (Home Assistant). Action: `autoautopark.signal`. Action data:
   ```json
   {"signal": "driving_focus_off"}
   ```
   Turn off "Show When Run" if iOS offers it.
2. **Get Current Location** (Location). Under precision, a setting around ten metres is
   enough and saves battery.
3. **Update location** (Home Assistant), with the result of step 2.

The signal comes first on purpose: if the location fails, Home Assistant still knows that
you stopped, and asks the phone for a position itself.

### AutoAutoPark Departure

1. **Perform action**, `autoautopark.signal`:
   ```json
   {"signal": "driving_focus_on"}
   ```

No location here. Home Assistant asks for one only if a parking session may be running.

### AutoAutoPark Parking App Opened

1. **Perform action**, `autoautopark.signal`:
   ```json
   {"signal": "parking_app_opened"}
   ```

### AutoAutoPark Open Q-Park

1. **Open App**: Q-Park.

The name must be exactly `AutoAutoPark Open Q-Park`, because the notification button
starts it by name. For another app, use the name you chose in Home Assistant, such as
`AutoAutoPark Open EasyPark`.

### Several cars

Add the name of the car, as entered in Home Assistant:

```json
{"signal": "vehicle_bluetooth_connected", "vehicle": "Tesla"}
```

Driving Focus does not say which car you are in. With several cars, use a Bluetooth
automation per car instead of the Focus automations.

## 2. The personal automations

Shortcuts > **Automation** > **+**. Choose **Run Immediately** each time, and switch off
**Notify When Run**.

| Trigger | Setting | Shortcut |
|---|---|---|
| Driving (under Focus) | When Turning Off | AutoAutoPark Arrival |
| Driving (under Focus) | When Turning On | AutoAutoPark Departure |
| App: Q-Park | Is Opened | AutoAutoPark Parking App Opened |

Use the action **Run Shortcut** and pick the shortcut in it. Do not use **Open Shortcut**:
that only shows the shortcut in the editor and sends nothing. In Dutch, "Voer opdracht
uit" is right, and an action that reads "Open AutoAutoPark Departure" is wrong.

Then check two things in each automation. The action names the AutoAutoPark shortcut, not
the automation itself, which some iOS versions also offer in the list. And the trigger
does not say that the automation is switched off.

### Optional extra signals

- **CarPlay**: Connects sends `carplay_connected`, Disconnects sends
  `carplay_disconnected`. A good replacement for Driving Focus if your car has CarPlay.
- **Bluetooth**: choose your car. Apple's guide only describes connecting. If your iOS
  also shows "Is Disconnected", send `vehicle_bluetooth_disconnected` with it. If not,
  leave Bluetooth out and rely on Driving Focus.

Copy Arrival or Departure and change the signal. Keep the location steps in the arrival
version.

## 3. Test it at home

1. Run **Departure** by hand. The state in Home Assistant becomes Driving.
2. Run **Arrival** by hand. After about 90 seconds it becomes Parked, without a question,
   because home is excluded. The first run asks for permissions: choose **Always Allow**.
3. Press **Test notification** on the AutoAutoPark device in Home Assistant.
4. Lock the phone and switch Driving Focus on and off in Control Center. The state must
   follow while the phone stays locked.
5. Switch Driving Focus on, lock the phone, and press **Test notification** in Home
   Assistant on another device. It must sound right away, because the stop reminder is
   sent the same way while you drive. If it does not, check **Critical Alerts** above.
6. Press **Practice trip** on the AutoAutoPark device. After ten seconds you get the
   parking question. Hold the notification for the buttons and answer with **Open** or
   **Already started**, switch Driving Focus on
   and lock the phone. A minute later the stop reminder must sound. Your real location
   and parking state are not changed, and nothing is started in the parking app.

## When Home Assistant is unreachable

Shortcuts has no "if this fails" step: when an action fails, the shortcut stops there. So
the fallback works the other way around. Set a reminder first, and clear it once Home
Assistant has answered. Add these steps to **Arrival**:

1. At the very top: **Add New Reminder** "AutoAutoPark: parkeren starten?", with an alert
   5 minutes from now.
2. At the very bottom: **Find Reminders** where Title is that text and Is Completed is
   off, then mark them as completed (in some iOS versions: **Edit Reminder**, Is
   Completed).

If Home Assistant answers, the reminder is gone before it sounds. If not, the iPhone
reminds you by itself. It cannot check where you are, so without a connection it also
sounds at home. This fallback is optional; try it with flight mode on before you trust it.
It covers starting only. For stopping, set a timer in the parking app.

## Links

- [Companion App: Apple App Intents](https://companion.home-assistant.io/docs/integrations/siri-shortcuts/)
- [Apple: automation triggers](https://support.apple.com/en-euro/guide/shortcuts/apde31e9638b/9.0/ios/26)
- [Apple: run a shortcut from a URL](https://support.apple.com/guide/shortcuts/apd624386f42/ios)
