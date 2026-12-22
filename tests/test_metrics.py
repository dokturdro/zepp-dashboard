import base64
import json
from datetime import datetime

from zepp_dashboard import metrics


def encode(value: object) -> str:
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    return base64.b64encode(raw).decode()


def band_record(day: str, steps: int, sleep: dict[str, int], tz_seconds: int = 3600, data_hr: bytes = b"") -> dict:
    summary = {"tz": str(tz_seconds), "stp": {"ttl": steps}, "slp": sleep}
    return {"date_time": day, "summary": encode(summary), "data_hr": encode(data_hr)}


def local_ms(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp() * 1000)


NO_SLEEP = {"dp": 0, "lt": 0, "dt": 0, "wk": 0, "rhr": 0}


def test_daily_steps_reads_summary_totals():
    records = [band_record("2026-12-04", 5699, NO_SLEEP), band_record("2026-12-05", 2086, NO_SLEEP)]
    assert metrics.daily_steps(records) == [
        {"day": "2026-12-04", "value": 5699},
        {"day": "2026-12-05", "value": 2086},
    ]


def test_sleep_counts_deep_light_and_rem_but_not_awake_and_skips_nights_without_sleep():
    night = {"dp": 98, "lt": 226, "dt": 88, "wk": 2, "rhr": 77}
    records = [band_record("2026-12-04", 0, night), band_record("2026-12-05", 0, NO_SLEEP)]
    assert metrics.daily_sleep_hours(records) == [
        {"day": "2026-12-04", "value": 6.9, "deep": 1.63, "light": 3.77, "rem": 1.47}
    ]


def test_resting_heart_rate_skips_days_without_value():
    records = [band_record("2026-12-04", 0, {**NO_SLEEP, "rhr": 77}), band_record("2026-12-05", 0, NO_SLEEP)]
    assert metrics.daily_resting_heart_rate(records) == [{"day": "2026-12-04", "value": 77}]


def test_heart_rate_maps_minute_bytes_to_timestamps_from_local_midnight():
    # 2026-12-05 00:00 at UTC+1 is 2026-12-04 23:00 UTC.
    midnight = int(datetime.fromisoformat("2026-12-04T23:00:00+00:00").timestamp())
    record = band_record("2026-12-05", 0, NO_SLEEP, tz_seconds=3600, data_hr=bytes([60, 254, 0, 72]))
    assert metrics.heart_rate([record], since=midnight) == [
        {"timestamp": midnight, "value": 60},
        {"timestamp": midnight + 180, "value": 72},
    ]
    assert metrics.heart_rate([record], since=midnight + 60) == [{"timestamp": midnight + 180, "value": 72}]


def test_daily_hrv_keeps_the_last_record_of_a_day_and_skips_missing_readings():
    def score(timestamp_ms: int, hrv: str) -> dict:
        return {"timestamp": str(timestamp_ms), "sleepHRV": hrv}

    readiness = [
        score(local_ms("2026-12-04 00:00"), "40"),
        score(local_ms("2026-12-04 00:00"), "45"),
        score(local_ms("2026-12-05 00:00"), "255"),
    ]
    assert metrics.daily_hrv(readiness) == [{"day": "2026-12-04", "value": 45}]


def test_daily_spo2_averages_valid_spot_checks_per_local_day():
    def spot_check(timestamp_ms: int, spo2: int) -> dict:
        return {"timestamp": timestamp_ms, "extra": json.dumps({"spo2": spo2})}

    checks = [
        spot_check(local_ms("2026-12-04 08:00"), 96),
        spot_check(local_ms("2026-12-04 09:00"), 97),
        spot_check(local_ms("2026-12-04 10:00"), 0),
        spot_check(local_ms("2026-12-05 08:00"), 98),
    ]
    assert metrics.daily_spo2(checks) == [
        {"day": "2026-12-04", "value": 96.5},
        {"day": "2026-12-05", "value": 98},
    ]


def test_daily_stress_regroups_points_by_local_day_and_drops_points_before_since():
    points = [
        {"time": local_ms("2026-12-03 23:30"), "value": 90},
        {"time": local_ms("2026-12-04 10:00"), "value": 20},
        {"time": local_ms("2026-12-04 11:00"), "value": 30},
        {"time": local_ms("2026-12-05 00:30"), "value": 40},
    ]
    record = {"data": json.dumps(points)}
    since = local_ms("2026-12-04 00:00") // 1000
    assert metrics.daily_stress([record], since) == [
        {"day": "2026-12-04", "value": 25},
        {"day": "2026-12-05", "value": 40},
    ]
