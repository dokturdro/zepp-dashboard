# zepp-dashboard

Local web dashboard for Amazfit health data, read from the Zepp cloud through its unofficial API. Shows steps, sleep, heart rate, resting heart rate, heart rate variability, SpO2 and stress, plus a workouts page with per-workout heart rate. Keep using the Zepp app as usual; the dashboard reads what it syncs.

The API is reverse-engineered and can break when Zepp changes it. Decoding lives in [`metrics.py`](src/zepp_dashboard/metrics.py) and [`workouts.py`](src/zepp_dashboard/workouts.py) (including the workout type names), transport in [`zepp_api.py`](src/zepp_dashboard/zepp_api.py).

## Run

```sh
uv run zepp-dashboard login   # once: verifies and stores email + password in Windows Credential Manager
uv run zepp-dashboard serve   # opens http://127.0.0.1:8765; if already running, just opens it
```

The dashboard logs in as Zepp's web client, which has its own session next to the phone app's. It keeps that session in Credential Manager and only logs in again when Zepp rejects it.

For a desktop shortcut, point it at `uv run --project <path-to-this-repo> zepp-dashboard serve` with a minimized window. Closing that window stops the dashboard.

Data is fetched live on each page load; a 90-day view takes about 5 seconds.

## Test

```sh
uv run pytest
```
