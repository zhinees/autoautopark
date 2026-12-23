# Battery

**Target: less than one extra percentage point on a normal day.** This is a goal, not a
measured result.

## What uses power

| Event | On the phone |
|---|---|
| Each start and end of a drive | One short shortcut run by iOS |
| Parking | One position fix |
| Leaving while a session may be running | At most four position requests, usually one |
| Unanswered question | At most three more notifications |
| Everything else | Nothing |

There is no continuous GPS, no Bluetooth scanning and no polling. All calculations run in
Home Assistant. The car is never woken. The Companion App's own background location is
not part of AutoAutoPark, but it does need to be on.

## Measure it

Battery use varies a lot from day to day, so compare weeks and not days.

1. **Week A**: switch off the AutoAutoPark automations in Shortcuts.
2. **Week B**: switch them on.
3. Charge to the same level each evening. Keep the same routine and the same iOS version.
4. Each evening, write down from iOS Settings > Battery: screen-on time, and the share
   used by Home Assistant, Shortcuts and Location.
5. In Home Assistant, compare the phone's battery sensor over the same hours. Leave out
   days with unusual use.
6. Compare the median day of each week. A difference below about two points is within the
   normal noise, so repeat the weeks before drawing a conclusion.

If it costs too much, choose a lower location precision in the Arrival shortcut, and
check that Driving Focus follows car Bluetooth and not motion.
