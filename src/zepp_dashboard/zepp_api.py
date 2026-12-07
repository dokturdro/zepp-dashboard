"""Client for the unofficial Zepp cloud API used by the Zepp app.

Login is delegated to huami-token; the data endpoints are reverse-engineered and can change
without notice. This module only handles transport; decoding lives in `metrics`.
"""

from datetime import date
from http import HTTPStatus
from typing import Any

import requests
from huami_token.zepp import ZeppSession

BASE_URL = "https://api-mifit.zepp.com"
TIMEOUT_SECONDS = 30
EVENTS_PAGE_SIZE = 1000

JsonObject = dict[str, Any]


class ZeppApi:
    def __init__(self, email: str, password: str) -> None:
        self._session = ZeppSession(email, password)
        self._session.login()

    def logout(self) -> None:
        self._session.logout()

    def band_data(self, query_type: str, start: date, end: date) -> list[JsonObject]:
        """Daily band records; `query_type` is "summary" or "detail" (adds per-minute data)."""
        body = self._get(
            "/v1/data/band_data.json",
            {
                "query_type": query_type,
                "device_type": "android_phone",
                "userid": self._session.user_id,
                "from_date": start.isoformat(),
                "to_date": end.isoformat(),
            },
        )
        return body["data"]

    def events(self, event_type: str, start_ms: int, end_ms: int, sub_type: str | None = None) -> list[JsonObject]:
        """All events of a type in [start_ms, end_ms], oldest first.

        The API's `next` cursor is missing on some full pages, so paging continues from the
        last timestamp for as long as pages come back full.
        """
        items: list[JsonObject] = []
        params = {"eventType": event_type, "from": start_ms, "to": end_ms, "timeZone": "UTC", "limit": EVENTS_PAGE_SIZE}
        if sub_type:
            params["subType"] = sub_type
        while True:
            page = self._get(f"/users/{self._session.user_id}/events", params)["items"]
            items.extend(page)
            if len(page) < EVENTS_PAGE_SIZE:
                return items
            params["from"] = int(page[-1]["timestamp"]) + 1

    def workouts(self) -> list[JsonObject]:
        """Workout summaries of all sport types, newest first.

        Pages continue from the `next` track id until it is -1.
        """
        items: list[JsonObject] = []
        params = {"userid": self._session.user_id}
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
        response = self._request(path, params)
        if response.status_code == HTTPStatus.UNAUTHORIZED:
            # App tokens expire after some weeks; a fresh login gets a new one.
            self._session.login()
            response = self._request(path, params)
        response.raise_for_status()
        return response.json()

    def _request(self, path: str, params: dict[str, Any]) -> requests.Response:
        headers = {"apptoken": self._session.app_token, "appPlatform": "web", "appname": "com.xiaomi.hm.health"}
        return requests.get(BASE_URL + path, params=params, headers=headers, timeout=TIMEOUT_SECONDS)
