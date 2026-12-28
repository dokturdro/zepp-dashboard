import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from zepp_dashboard import zepp_api

PARALLEL_REQUESTS = 4


@pytest.fixture
def api(monkeypatch):
    """A client whose stored token "old" is rejected; all first requests are rejected at the same time."""
    all_rejected = threading.Barrier(PARALLEL_REQUESTS)

    def get(url, params, headers, timeout):
        if headers["apptoken"] == "new":
            return SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: {"data": []})
        all_rejected.wait(timeout=5)
        return SimpleNamespace(status_code=401)

    monkeypatch.setattr(zepp_api.credentials, "load_session", lambda: ("old", "1"))
    monkeypatch.setattr(zepp_api.credentials, "load", lambda: ("me@example.com", "password"))
    monkeypatch.setattr(zepp_api.requests, "get", get)
    return zepp_api.ZeppApi()


def fetch_in_parallel(api: zepp_api.ZeppApi) -> list:
    with ThreadPoolExecutor(PARALLEL_REQUESTS) as pool:
        return [pool.submit(api.workout_detail, "1", "source") for _ in range(PARALLEL_REQUESTS)]


def test_login_uses_the_web_client_name_so_the_phone_session_survives(monkeypatch):
    sent = {}

    def post(url, data, headers, **kwargs):
        if url.endswith("/registrations/tokens"):
            return SimpleNamespace(status_code=303, headers={"Location": "https://example.com/?access=a&refresh=r"})
        sent.update(data)
        token_info = {"login_token": "login", "app_token": "app", "user_id": "1"}
        return SimpleNamespace(status_code=200, json=lambda: {"token_info": token_info})

    monkeypatch.setattr(zepp_api.requests, "post", post)
    monkeypatch.setattr(zepp_api.credentials, "save_session", lambda *session: None)
    assert zepp_api.log_in("me@example.com", "password") == ("app", "1")
    assert sent["app_name"] == "com.huami.webapp"


def test_parallel_rejections_share_one_login(api, monkeypatch):
    logins = []
    monkeypatch.setattr(zepp_api, "log_in", lambda *credentials: logins.append(1) or ("new", "1"))
    assert [future.result() for future in fetch_in_parallel(api)] == [[]] * PARALLEL_REQUESTS
    assert len(logins) == 1


def test_a_passing_server_error_is_retried_once(monkeypatch):
    statuses = iter([503, 200])
    monkeypatch.setattr(zepp_api.credentials, "load_session", lambda: ("app", "1"))
    monkeypatch.setattr(
        zepp_api.requests,
        "get",
        lambda *args, **kwargs: SimpleNamespace(
            status_code=next(statuses), raise_for_status=lambda: None, json=lambda: {"data": []}
        ),
    )
    assert zepp_api.ZeppApi().workout_detail("1", "source") == []


def test_a_failed_login_is_not_repeated_by_waiting_requests(api, monkeypatch):
    logins = []

    def fail(*credentials):
        logins.append(1)
        raise RuntimeError("login failed")

    monkeypatch.setattr(zepp_api, "log_in", fail)
    errors = [type(future.exception()) for future in fetch_in_parallel(api)]
    assert len(logins) == 1
    assert sorted(error.__name__ for error in errors) == ["LoginCooldownError"] * 3 + ["RuntimeError"]
