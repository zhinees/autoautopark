# Changelog

## 0.1.5 - 2026-12-23

Tapping a reminder opens the parking app instead of Home Assistant. The other answers are
still behind a long press.

## 0.1.4 - 2026-12-23

A new button, Practice trip, plays a whole trip with real notifications on the phone. The
location of the phone and the real parking state are not touched.

## 0.1.3 - 2026-12-23

The stop reminder and the test notification are critical alerts, because the Driving Focus
of iOS holds back time-sensitive ones. Can be switched off under Phone and places.

## 0.1.2 - 2026-12-23

RDW parking zones cover the whole Netherlands instead of 40 km around home. The distance
setting is gone, and the data is downloaded again after updating.

The test notification is now time-sensitive, like the real reminders.

## 0.1.1 - 2026-12-23

Setup asks about RDW parking zones and suggests them in the Netherlands. A new sensor
shows what the RDW data says about the place where the car is parked.

An unanswered start question repeats, and has two new buttons: already started, and not
again today. In a zone known to be paid, driving off without having answered gives a stop
reminder too.

Parked for free: it asks shortly before paid hours start.

## 0.1.0 - not published

First version: arrival and departure detection, reminders with buttons, sessions that
survive a restart, excluded zones and places, several drivers and vehicles, optional gear
and lock sensors, optional RDW parking zones, and a Hermes skill.
