# Parking zones (optional)

Suggested during setup if Home Assistant is in the Netherlands. When on, AutoAutoPark can skip the question where parking is free, using
open data that Dutch towns publish through the RDW and the Nationaal Parkeer Register.

Change it under Configure > Dutch parking zones:

- **In a paid zone, outside paid hours**: skips only when a known paid zone is free now
  and stays free for the next hour. If the car is still there when paid hours come near,
  it asks then: 30 to 60 minutes before they start.
- **Also outside known paid zones**: also skips elsewhere, if the town does publish paid
  zones within 2 km. Quieter, but a missing zone in the data means a missed reminder.

The sensor "RDW parking zone" shows the answer for the place where you are parked, so you
can compare it with the sign.

## Evaluation

Checked in December 2026.

| Question | Finding |
|---|---|
| Areas | [GEOMETRIE GEBIED](https://data.overheid.nl/en/dataset/11382-open-data-parkeren--geometrie-gebied) (`nsk3-v9n7`), about 8,500 polygons in WGS84 |
| Zone identifiers | `areamanagerid` with `areaid`. Not always the code on the sign, so never shown |
| Paid or not | `usageid` in PARKEERGEBIED (`mz4f-59fw`), explained in GEBRUIKSDOEL (`qidm-7mkf`) |
| Paid hours | TIJDVAK (`ixf8-gtwq`), linked through GEBIED REGELING (`qtex-qwd8`) |
| Tariffs | Published in TARIEFDEEL (`534e-5vdg`). **Not used**: a wrong rate is worse than none |
| Maximum duration | `maxdurationright` in TIJDVAK, mostly 0. Not used |
| Coverage | 2,223 valid paid areas of 117 managers, 2,209 with paid hours (23 December 2026) |
| Freshness | Tables changed between 4 and 23 December 2026 when checked. Quality differs per town |
| License | CC0, free to reuse |
| Format | [NPR description of the tables](https://www.nationaalparkeerregister.nl/) |

## How it is used

- Whole tables, about 40 MB, are downloaded by Home Assistant once a week and reduced to the
  paid areas of the whole country, about 3 MB. A check takes no network and reveals no place.
- A position close to the edge of a zone counts as inside it.
- Public holidays and shopping Sundays only ever add paid time, because towns differ.
- Unclear day names, such as football evenings or typing errors, never count as free.
- Missing rules give "unknown", which means that you are asked.
- If a download fails, the old data stays in use. `autoautopark.update_parking_data`
  updates at once.

**The sign in the street always wins.**

To check the live data yourself: `python3 parking-data/validate_live.py`.
