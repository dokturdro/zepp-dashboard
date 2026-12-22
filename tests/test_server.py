import json
import threading
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest
import requests

from zepp_dashboard import server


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
