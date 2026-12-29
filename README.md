# zepp-dashboard

Local web dashboard for Amazfit health data, read from the Zepp cloud through its unofficial API. It has three pages:

- **Daily health:** 7, 30 or 90 days of heart, stress, recovery, sleep, activity, training load and weight. Points and bars show their value, colored from good to bad by the rules of thumb in [`ratings.js`](src/zepp_dashboard/static/ratings.js). Dotted lines mark your usual range, the middle two thirds of the days shown. Click a day to open it.
- **Day view:** one day on a shared time axis, from falling asleep to midnight: sleep stages and naps, heart rate, stress, BioCharge, heart rate variability, respiratory rate, SpO2 and steps, with workouts shaded and marked with an icon.
- **Workouts:** all workouts by week with weekly totals, as a list or a calendar. Click one to open it, laid out like in Intervals.icu: its figures, then heart rate colored by zone, power, speed and altitude on one axis of moving time, then time per zone. Point at the charts to read all values at that moment.

Charts without data for your watch are hidden. The pages follow the system's light or dark theme; the ◐ button switches it. Keep using the Zepp app as usual; the dashboard reads what it syncs.

The API is reverse-engineered and can break when Zepp changes it. Decoding lives in [`metrics.py`](src/zepp_dashboard/metrics.py) and [`workouts.py`](src/zepp_dashboard/workouts.py) (including the workout type names; their icons are in [`icons.js`](src/zepp_dashboard/static/icons.js)), transport in [`zepp_api.py`](src/zepp_dashboard/zepp_api.py).

## Run

```sh
uv run zepp-dashboard login   # once: verifies and stores email + password in Windows Credential Manager
uv run zepp-dashboard serve   # opens http://127.0.0.1:8765; if already running, just opens it
```

The dashboard logs in as Zepp's web client, which has its own session next to the phone app's. It keeps that session in Credential Manager and only logs in again when Zepp rejects it.

For a desktop shortcut, point it at `uv run --project <path-to-this-repo> zepp-dashboard serve` with a minimized window. Closing that window stops the dashboard.

Zepp stores heart rate zones with each workout, so changing them in the app doesn't affect older ones. To use your own for all workouts, give the lowest bpm of zones 1 to 5, or of cycling zones 1 to 7; without numbers, the command goes back to Zepp's:

```sh
uv run zepp-dashboard zones 110 125 140 155 170
uv run zepp-dashboard zones 115 125 140 150 160 165 170
```

Data is fetched live on each page load; a 90-day view takes about 5 seconds, a single day about 1.

## Test

```sh
uv run pytest
```
