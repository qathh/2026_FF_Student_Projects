# How Reliable Is Vilnius Public Transport?

*Work in progress.*

**Question:** How punctual are Vilnius buses and trolleybuses, how often do
they bunch together, and where in the city do they slow down?

## Data

- **Live vehicle positions**: https://www.stops.lt/vilnius/gps_full.txt
  (one row per vehicle: route, position, speed, delay against the timetable,
  gap to the vehicle ahead and behind). The feed shows only the current
  moment, so `scripts/collect.py` saves a snapshot every minute into
  `data/raw/gps/`.
- **Timetable (GTFS)**: https://www.stops.lt/vilnius/vilnius/gtfs.zip,
  saved into `data/raw/gtfs/` by the same script.

## Collecting data

From this folder:

```bash
python scripts/collect.py
```

Leave it running; stop it with `Ctrl+C`. Settings are in `config.json`.
