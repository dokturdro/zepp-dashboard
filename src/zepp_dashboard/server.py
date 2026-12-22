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

from zepp_dashboard import metrics, workouts
from zepp_dashboard.zepp_api import ZeppApi, describe_error

STATIC = files("zepp_dashboard").joinpath("static")
PAGES = {"/": "index.html", "/workouts": "workouts.html"}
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
    since = int(datetime.combine(first_day, datetime.min.time()).timestamp())
    # Each fetch is a separate round trip to Zepp, so they run in parallel.
    with ThreadPoolExecutor() as pool:
        summaries = pool.submit(api.band_data, "summary", first_day, today)
        spot_checks = pool.map(
            lambda window: api.events("blood_oxygen", *window, sub_type="click"), spot_check_windows(since, now)
        )
        stress_days = pool.submit(api.events, "all_day_stress", (since - DAY_SECONDS) * 1000, now * 1000)
        readiness = pool.submit(api.events, "readiness", since * 1000, now * 1000, sub_type="watch_score")
        details = pool.submit(api.band_data, "detail", today - timedelta(days=1), today)
    return {
        "steps": metrics.daily_steps(summaries.result()),
        "sleepHours": metrics.daily_sleep_hours(summaries.result()),
        "restingHeartRate": metrics.daily_resting_heart_rate(summaries.result()),
        "hrv": metrics.daily_hrv(readiness.result()),
        "spo2": metrics.daily_spo2(chain.from_iterable(spot_checks)),
        "stress": metrics.daily_stress(stress_days.result(), since),
        "heartRate24h": metrics.heart_rate(details.result(), now - DAY_SECONDS),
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

    def _send_workout_detail(self, track_id: str, source: str) -> None:
        if not track_id.isdigit() or not source:
            self._send_error(HTTPStatus.BAD_REQUEST, "trackid (digits) and source are required")
            return
        self._send_json(lambda: {"heartRate": workouts.heart_rate(self.api.workout_detail(track_id, source))})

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
