"""Client for the unofficial Zepp cloud API used by the Zepp app.

Login is delegated to huami-token; the data endpoints are reverse-engineered and can change
without notice. This module handles transport and the session; decoding lives in `metrics` and `workouts`.
"""

import threading
import time
from datetime import date
from http import HTTPStatus
from typing import Any

import requests
from huami_token.constants import PAYLOADS
from huami_token.errors import AuthenticationError
from huami_token.zepp import ZeppSession

from zepp_dashboard import credentials

BASE_URL = "https://api-mifit.zepp.com"
TIMEOUT_SECONDS = 30
EVENTS_PAGE_SIZE = 1000
# Zepp rate-limits logins, so a rejected session is renewed at most this often.
LOGIN_COOLDOWN_SECONDS = 60

# Zepp appears to keep one session per account and app name. huami-token logs in under the phone
# app's name, which signs the phone out; the web client's name gets a session of its own.
PAYLOADS.ZEPP_LOGIN.value["app_name"] = "com.huami.webapp"

JsonObject = dict[str, Any]


class LoginCooldownError(Exception):
    def __init__(self) -> None:
        super().__init__(
            f"Zepp rejected the session, and the last login attempt was under {LOGIN_COOLDOWN_SECONDS} s ago. "
            "Wait a minute and reload; if it keeps failing, run `zepp-dashboard login`."
        )


def describe_error(error: Exception) -> str:
    """What went wrong, without the URLs and user ids that network error texts contain."""
    match error:
        case requests.HTTPError():
            return f"Zepp answered with HTTP status {error.response.status_code}."
        case requests.ConnectionError() | requests.Timeout():
            return "Zepp could not be reached. Check the internet connection."
        case AuthenticationError() | LoginCooldownError() | credentials.MissingCredentialsError():
            return str(error)
        case _:
            return f"Unexpected problem ({type(error).__name__}); the dashboard's console window has the details."


def log_in(email: str, password: str) -> tuple[str, str]:
    """Start a new session, store it and return its app token and user id."""
    session = ZeppSession(email, password)
    session.login()
    credentials.save_session(session.app_token, session.user_id)
    return session.app_token, session.user_id


class ZeppApi:
    """Reuses the stored session, logging in only when there is none or Zepp rejects it."""

    def __init__(self) -> None:
        self._app_token, self._user_id = credentials.load_session() or log_in(*credentials.load())
        self._login_lock = threading.Lock()
        self._last_login_attempt = float("-inf")

    def band_data(self, query_type: str, start: date, end: date) -> list[JsonObject]:
        """Daily band records; `query_type` is "summary" or "detail" (adds per-minute data)."""
        body = self._get(
            "/v1/data/band_data.json",
            {
                "query_type": query_type,
                "device_type": "android_phone",
                "userid": self._user_id,
                "from_date": start.isoformat(),
                "to_date": end.isoformat(),
            },
        )
        return body["data"]

    def events(self, event_type: str, start_ms: int, end_ms: int, sub_type: str | None = None) -> list[JsonObject]:
        """All events of a type in [start_ms, end_ms], oldest first."""
        return self._events(f"/users/{self._user_id}/events", event_type, start_ms, end_ms, sub_type)

    def device_events(self, event_type: str, start_ms: int, end_ms: int, sub_type: str) -> list[JsonObject]:
        """Like `events`, for the types that only the newer endpoint serves; it nests their data in `value`."""
        return self._events("/v2/users/me/events", event_type, start_ms, end_ms, sub_type)

    def _events(
        self, path: str, event_type: str, start_ms: int, end_ms: int, sub_type: str | None
    ) -> list[JsonObject]:
        """The API's `next` cursor is missing on some full pages, so paging continues from the
        last timestamp for as long as pages come back full.
        """
        items: list[JsonObject] = []
        params = {"eventType": event_type, "from": start_ms, "to": end_ms, "timeZone": "UTC", "limit": EVENTS_PAGE_SIZE}
        if sub_type:
            params["subType"] = sub_type
        while True:
            page = self._get(path, params)["items"]
            items.extend(page)
            if len(page) < EVENTS_PAGE_SIZE:
                return items
            params["from"] = int(page[-1]["timestamp"]) + 1

    def training_load(self, start: date, end: date) -> list[JsonObject]:
        """Daily training load with its 7-day sum and Zepp's target range, oldest first."""
        params = {"startDay": start.isoformat(), "endDay": end.isoformat(), "limit": 900, "isReverse": "false"}
        return self._get(f"/v2/watch/users/{self._user_id}/WatchSportStatistics/SPORT_LOAD", params)["items"]

    def weights(self, start: int, end: int) -> list[JsonObject]:
        """Weight records in [start, end], in epoch seconds."""
        return self._get(f"/users/{self._user_id}/members/-1/weightRecords", {"fromTime": start, "toTime": end})["items"]

    def workouts_before(self, end: int) -> list[JsonObject]:
        """The latest page of workout summaries that started before `end`, newest first."""
        params = {"userid": self._user_id, "trackid": end}
        return self._get("/v1/sport/run/history.json", params)["data"]["summary"]

    def workouts(self) -> list[JsonObject]:
        """Workout summaries of all sport types, newest first.

        Pages continue from the `next` track id until it is -1.
        """
        items: list[JsonObject] = []
        params = {"userid": self._user_id}
        while True:
            data = self._get("/v1/sport/run/history.json", params)["data"]
            items.extend(data["summary"])
            if data["next"] == -1:
                return items
            params["trackid"] = data["next"]

    def workout_detail(self, track_id: str, source: str) -> JsonObject:
        """Per-second series of one workout; `source` comes from its summary."""
        return self._get("/v1/sport/run/detail.json", {"trackid": track_id, "source": source})["data"]

    def _get(self, path: str, params: dict[str, Any]) -> JsonObject:
        app_token = self._app_token
        response = self._request(app_token, path, params)
        if response.status_code == HTTPStatus.UNAUTHORIZED:
            self._renew_session(app_token)
            response = self._request(self._app_token, path, params)
        if response.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR:
            # A page load makes over a dozen requests, so one passing server error shouldn't fail it.
            response = self._request(self._app_token, path, params)
        response.raise_for_status()
        return response.json()

    def _renew_session(self, rejected_token: str) -> None:
        """Log in again, once for all parallel requests that were rejected with the same token."""
        with self._login_lock:
            if self._app_token != rejected_token:
                return
            if time.monotonic() - self._last_login_attempt < LOGIN_COOLDOWN_SECONDS:
                raise LoginCooldownError()
            self._last_login_attempt = time.monotonic()
            self._app_token, self._user_id = log_in(*credentials.load())

    def _request(self, app_token: str, path: str, params: dict[str, Any]) -> requests.Response:
        headers = {"apptoken": app_token, "appPlatform": "web", "appname": "com.xiaomi.hm.health"}
        return requests.get(BASE_URL + path, params=params, headers=headers, timeout=TIMEOUT_SECONDS)
