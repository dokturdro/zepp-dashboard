import json
import threading
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest
import requests

from zepp_dashboard import server, settings


class FailingApi:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def workouts(self):
        raise self.error


def http_error() -> requests.HTTPError:
    response = requests.Response()
    response.status_code = 403
    return requests.HTTPError("403 for url: https://example.com/users/12345/events", response=response)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (http_error(), "HTTP status 403"),
        (requests.ConnectionError("https://example.com/users/12345"), "could not be reached"),
        # Not encodable in an HTTP status line, which is Latin-1.
        (ValueError("zażółć 12345"), "ValueError"),
    ],
)
def test_failures_are_reported_as_json_without_user_ids(error, expected):
    http_server = server.create(FailingApi(error), 0)
    threading.Thread(target=http_server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(HTTPError) as caught:
            urlopen(f"http://127.0.0.1:{http_server.server_port}/api/workouts", timeout=5)
        message = json.load(caught.value)["error"]
    finally:
        http_server.shutdown()
        http_server.server_close()
    assert caught.value.code == 502
    assert expected in message
    assert "12345" not in message


@pytest.mark.parametrize("day", ["", "today", "2999-01-01"])
def test_day_view_rejects_invalid_and_future_dates(day):
    http_server = server.create(FailingApi(AssertionError("no request expected")), 0)
    threading.Thread(target=http_server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(HTTPError) as caught:
            urlopen(f"http://127.0.0.1:{http_server.server_port}/api/day?date={day}", timeout=5)
    finally:
        http_server.shutdown()
        http_server.server_close()
    assert caught.value.code == 400


def test_spot_check_windows_cover_the_range_without_gaps_or_overlap():
    since, now = 1_000, 1_000 + 40 * server.DAY_SECONDS
    windows = server.spot_check_windows(since, now)
    assert len(windows) == 3
    assert (windows[0][0], windows[-1][1]) == (since * 1000, now * 1000)
    assert all(end + 1 == next_start for (_, end), (next_start, _) in zip(windows, windows[1:]))


def test_own_zones_replace_the_latest_workouts_zones(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ZONES_FILE", tmp_path / "new" / "zones.json")
    latest = {"heart_range": "0,87;0,104;0,121;29,139;529,156;26,174"}
    assert server.zone_bounds([latest]) == [0, 88, 105, 122, 140, 157]
    settings.save_zones([125, 138, 151, 164, 177])
    assert server.zone_bounds([latest]) == [0, 125, 138, 151, 164, 177]
    settings.reset_zones()
    assert server.zone_bounds([]) == []
