"""Local web server that serves the dashboard pages and their data as JSON."""

import json
import sys
import time
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from itertools import chain
from pathlib import PurePosixPath
from urllib.parse import parse_qs, urlparse

from zepp_dashboard import metrics, settings, workouts
from zepp_dashboard.zepp_api import JsonObject, ZeppApi, describe_error

STATIC = files("zepp_dashboard").joinpath("static")
PAGES = {"/": "index.html", "/day": "day.html", "/workouts": "workouts.html"}
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
}

DAY_SECONDS = 24 * 3600
# SpO2 spot checks run to ~150 a day, so long ranges cost many paged requests per page load.
MAX_DAYS = 90
# Pages of one query load one after another, so spot checks are queried in windows of about two pages.
SPOT_CHECK_WINDOW_SECONDS = 15 * DAY_SECONDS


def spot_check_windows(since: int, now: int) -> list[tuple[int, int]]:
    """Adjoining [start, end] ranges in epoch ms that cover [since, now] without overlap."""
    starts = range(since, now + 1, SPOT_CHECK_WINDOW_SECONDS)
    return [(start * 1000, min((start + SPOT_CHECK_WINDOW_SECONDS) * 1000 - 1, now * 1000)) for start in starts]


def dashboard(api: ZeppApi, days: int, now: int) -> dict[str, metrics.Series]:
    today = date.fromtimestamp(now)
    first_day = today - timedelta(days=days - 1)
    # Daily series start at local midnight so the oldest day isn't a partial total.
    since = metrics.local_midnight(first_day)
    # Records that Zepp buckets by UTC day are fetched a day early to complete the oldest local day.
    since_utc_day = since - DAY_SECONDS
    # Each fetch is a separate round trip to Zepp, so they run in parallel.
    with ThreadPoolExecutor() as pool:
        summaries = pool.submit(api.band_data, "summary", first_day, today)
        spot_checks = pool.map(
            lambda window: api.events("blood_oxygen", *window, sub_type="click"), spot_check_windows(since, now)
        )
        stress_days = pool.submit(api.events, "all_day_stress", since_utc_day * 1000, now * 1000)
        respiration = pool.submit(
            api.device_events, "RespiratoryRate", since_utc_day * 1000, now * 1000, sub_type="real_data"
        )
        readiness = pool.submit(api.events, "readiness", since * 1000, now * 1000, sub_type="watch_score")
        oxygen_dips = pool.submit(api.events, "blood_oxygen", since * 1000, now * 1000, sub_type="odi")
        pai = pool.submit(api.events, "PaiHealthInfo", since * 1000, now * 1000)
        loads = pool.submit(api.training_load, first_day, today)
        weights = pool.submit(api.weights, since, now)
        details = pool.submit(api.band_data, "detail", today - timedelta(days=1), today)
    return {
        "steps": metrics.daily_steps(summaries.result()),
        "distance": metrics.daily_distance(summaries.result()),
        "calories": metrics.daily_calories(summaries.result()),
        "trainingLoad": metrics.daily_training_load(loads.result()),
        "weeklyTrainingLoad": metrics.weekly_training_load(loads.result()),
        "pai": metrics.daily_pai(pai.result()),
        "weight": metrics.weight(weights.result()),
        "sleepHours": metrics.daily_sleep_hours(summaries.result()),
        "sleepScore": metrics.daily_sleep_score(summaries.result()),
        "napMinutes": metrics.daily_nap_minutes(summaries.result()),
        "oxygenDips": metrics.daily_oxygen_dips(oxygen_dips.result()),
        "readiness": metrics.daily_readiness(readiness.result()),
        "skinTemperature": metrics.daily_skin_temperature(readiness.result()),
        "respiratoryRate": metrics.daily_average(metrics.respiratory_rate(respiration.result()), since),
        "restingHeartRate": metrics.daily_resting_heart_rate(summaries.result()),
        "restingHeartRateBaseline": metrics.daily_resting_heart_rate_baseline(readiness.result()),
        "hrv": metrics.daily_hrv(readiness.result()),
        "hrvBaseline": metrics.daily_hrv_baseline(readiness.result()),
        "spo2": metrics.daily_average(metrics.spo2(chain.from_iterable(spot_checks))),
        "stress": metrics.daily_average(metrics.stress(stress_days.result()), since),
        "lastNight": metrics.last_night(summaries.result()),
        "heartRate24h": metrics.heart_rate(details.result(), now - DAY_SECONDS),
        "stress24h": [
            point for point in metrics.stress(stress_days.result()) if point["timestamp"] >= now - DAY_SECONDS
        ],
    }


def day_timeline(api: ZeppApi, day: date) -> dict[str, object]:
    """Everything recorded on one day, from falling asleep the evening before (or midnight) to midnight."""
    midnight, end = metrics.local_midnight(day), metrics.local_midnight(day + timedelta(days=1))
    fetch_start = midnight - DAY_SECONDS
    window = (fetch_start * 1000, end * 1000 - 1)
    with ThreadPoolExecutor() as pool:
        details = pool.submit(api.band_data, "detail", day - timedelta(days=1), day)
        stress_days = pool.submit(api.events, "all_day_stress", *window)
        spot_checks = pool.submit(api.events, "blood_oxygen", *window, sub_type="click")
        charge = pool.submit(api.device_events, "Charge", *window, sub_type="real_data")
        hrv = pool.submit(api.device_events, "HRVRMSSD", *window, sub_type="real_data")
        respiration = pool.submit(api.device_events, "RespiratoryRate", *window, sub_type="real_data")
        recent_workouts = pool.submit(api.workouts_before, end)
    earlier_workouts = recent_workouts.result()
    today = [item for item in details.result() if item["date_time"] == day.isoformat()]
    sleep = [stage for item in today for stage in metrics.sleep_stages(item)]
    start = min([midnight] + [stage["start"] for stage in sleep])
    series = {
        "heartRate": metrics.heart_rate(details.result(), start),
        "bioCharge": metrics.bio_charge(charge.result()),
        "stress": metrics.stress(stress_days.result()),
        "hrv": metrics.hrv(hrv.result()),
        "respiratoryRate": metrics.respiratory_rate(respiration.result()),
        "spo2": metrics.spo2(spot_checks.result()),
        "steps": metrics.steps(today),
    }
    totals = {
        "sleepHours": metrics.daily_sleep_hours(today),
        "sleepScore": metrics.daily_sleep_score(today),
        "napMinutes": metrics.daily_nap_minutes(today),
        "restingHeartRate": metrics.daily_resting_heart_rate(today),
        "steps": metrics.daily_steps(today),
    }
    return {
        "start": start,
        "end": end,
        "totals": {key: values[0]["value"] if values else None for key, values in totals.items()},
        "zoneBounds": zone_bounds(earlier_workouts),
        "sleep": sleep,
        "workouts": [
            {"start": int(item["trackid"]), "end": int(item["end_time"]), "type": workouts.type_name(item["type"])}
            for item in reversed(earlier_workouts)
            if int(item["trackid"]) >= start
        ],
        **{key: [point for point in points if start <= point["timestamp"] < end] for key, points in series.items()},
    }


def zone_bounds(earlier_workouts: list[JsonObject]) -> list[int]:
    """The lowest bpm of each zone: the user's own, or those of the latest workout, as Zepp has them only there."""
    if own_zones := settings.load_zones():
        return [0, *own_zones]
    return [zone["minBpm"] for item in earlier_workouts[:1] for zone in workouts.heart_rate_zones(item)]


def workout_detail(api: ZeppApi, track_id: str, source: str) -> dict[str, metrics.Series | None]:
    detail = api.workout_detail(track_id, source)
    heart_rates = workouts.heart_rate(detail)
    own_zones = settings.load_zones()
    return {
        # Without own zones, the page shows the ones in the workout's summary.
        "heartRateZones": workouts.time_in_zones(heart_rates, [0, *own_zones]) if own_zones else None,
        "heartRate": heart_rates,
        "speed": workouts.speed(detail),
        "altitude": workouts.altitude(detail),
        "power": workouts.power(detail),
    }


class DashboardHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, api: ZeppApi, **kwargs) -> None:
        self.api = api
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        if url.path in PAGES:
            self._send_static(PAGES[url.path])
        elif url.path.startswith("/static/"):
            self._send_static(url.path.removeprefix("/static/"))
        elif url.path == "/api/dashboard":
            self._send_dashboard(query.get("days", "30"))
        elif url.path == "/api/day":
            self._send_day(query.get("date", ""))
        elif url.path == "/api/workouts":
            self._send_json(lambda: [workouts.summary(item) for item in self.api.workouts()])
        elif url.path == "/api/workouts/detail":
            self._send_workout_detail(query.get("trackid", ""), query.get("source", ""))
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def _send_static(self, name: str) -> None:
        resource = STATIC.joinpath(name)
        content_type = CONTENT_TYPES.get(PurePosixPath(name).suffix)
        if "/" in name or "\\" in name or not content_type or not resource.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self._send(HTTPStatus.OK, content_type, resource.read_bytes())

    def _send_dashboard(self, days_param: str) -> None:
        if not days_param.isdigit() or not 1 <= int(days_param) <= MAX_DAYS:
            self._send_error(HTTPStatus.BAD_REQUEST, f"days must be an integer from 1 to {MAX_DAYS}")
            return
        self._send_json(lambda: dashboard(self.api, int(days_param), int(time.time())))

    def _send_day(self, date_param: str) -> None:
        try:
            day = date.fromisoformat(date_param)
        except ValueError:
            day = None
        if day is None or day > date.today():
            self._send_error(HTTPStatus.BAD_REQUEST, "date must be a day up to today, as YYYY-MM-DD")
            return
        self._send_json(lambda: day_timeline(self.api, day))

    def _send_workout_detail(self, track_id: str, source: str) -> None:
        if not track_id.isdigit() or not source:
            self._send_error(HTTPStatus.BAD_REQUEST, "trackid (digits) and source are required")
            return
        self._send_json(lambda: workout_detail(self.api, track_id, source))

    def _send_json(self, fetch: Callable[[], object]) -> None:
        try:
            data = fetch()
        except Exception as error:
            # Zepp's API is unofficial and may change; surface the failure on the page and console.
            traceback.print_exc()
            self._send_error(HTTPStatus.BAD_GATEWAY, describe_error(error))
            return
        self._send(HTTPStatus.OK, "application/json", json.dumps(data).encode())

    def _send_error(self, status: HTTPStatus, message: str) -> None:
        self._send(status, "application/json", json.dumps({"error": message}).encode())

    def _send(self, status: HTTPStatus, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class DashboardServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address) -> None:
        # A browser that reloads or leaves mid-load drops its connection; that isn't a server error.
        if isinstance(sys.exception(), ConnectionError):
            return
        super().handle_error(request, client_address)


def create(api: ZeppApi, port: int) -> DashboardServer:
    return DashboardServer(("127.0.0.1", port), partial(DashboardHandler, api=api))
