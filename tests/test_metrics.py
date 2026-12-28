import base64
import json
from datetime import datetime

from zepp_dashboard import metrics


def encode(value: object) -> str:
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    return base64.b64encode(raw).decode()


def band_record(day: str, steps: int, sleep: dict[str, int], data_hr: bytes = b"") -> dict:
    # Zepp sends the winter offset all year.
    summary = {"tz": "3600", "stp": {"ttl": steps}, "slp": sleep}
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
        {"day": "2026-12-04", "value": 6.9, "deep": 1.63, "light": 3.77, "rem": 1.47, "awakeMinutes": 2}
    ]


def test_resting_heart_rate_skips_days_without_value():
    records = [band_record("2026-12-04", 0, {**NO_SLEEP, "rhr": 77}), band_record("2026-12-05", 0, NO_SLEEP)]
    assert metrics.daily_resting_heart_rate(records) == [{"day": "2026-12-04", "value": 77}]


def test_heart_rate_maps_minute_bytes_to_timestamps_from_local_midnight():
    # 2026-12-05 00:00 at UTC+1 is 2026-12-04 23:00 UTC.
    midnight = local_ms("2026-07-05") // 1000
    record = band_record("2026-07-05", 0, NO_SLEEP, data_hr=bytes([60, 254, 0, 72]))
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


def test_stages_count_from_the_previous_midnight_and_include_their_last_minute():
    midnight = local_ms("2026-12-05") // 1000
    sleep = {
        **NO_SLEEP,
        "stage": [{"start": 1430, "stop": 1449, "mode": 4}, {"start": 1450, "stop": 1450, "mode": 7}],
        "odd_stage": [{"start": 2280, "stop": 2299, "mode": 5}, {"start": 2300, "stop": 2304, "mode": 7}],
    }
    record = band_record("2026-12-05", 0, sleep)
    assert metrics.sleep_stages(record) == [
        {"start": midnight - 600, "end": midnight + 600, "stage": "light"},
        {"start": midnight + 600, "end": midnight + 660, "stage": "awake"},
        {"start": midnight + 14 * 3600, "end": midnight + 14 * 3600 + 1200, "stage": "deep"},
        {"start": midnight + 14 * 3600 + 1200, "end": midnight + 14 * 3600 + 1500, "stage": "awake"},
    ]
    assert metrics.daily_nap_minutes([record]) == [{"day": "2026-12-05", "value": 20}]
    unworn = band_record("2026-12-06", 0, NO_SLEEP)
    assert metrics.last_night([record, unworn]) == metrics.sleep_stages(record)[:2]


def test_steps_sum_the_third_byte_of_each_minute_per_quarter_hour():
    midnight = local_ms("2026-12-05") // 1000
    record = {**band_record("2026-12-05", 0, NO_SLEEP), "data": encode(bytes([120, 9, 10]) * 15 + bytes([80, 9, 1]) * 15)}
    assert metrics.steps([record]) == [
        {"timestamp": midnight, "value": 150},
        {"timestamp": midnight + 900, "value": 15},
    ]


def test_respiratory_rate_counts_minutes_from_the_record_and_skips_unmeasured_ones():
    event = {"timestamp": 1_800_000_000_000, "value": {"measurements": encode(bytes([0, 14, 0, 15]))}}
    assert metrics.respiratory_rate([event]) == [
        {"timestamp": 1_800_000_060, "value": 14},
        {"timestamp": 1_800_000_180, "value": 15},
    ]


def test_bio_charge_keeps_the_parts_where_the_total_is_missing():
    sample = {"s": 60_000, "total": 255, "mental": 41.6, "physical": 70.2}
    event = {"value": {"startTime": 1_800_000_000_000, "samples": [sample]}}
    assert metrics.bio_charge([event]) == [{"timestamp": 1_800_000_060, "total": None, "mental": 42, "physical": 70}]


def test_training_load_skips_days_without_data():
    load = {"wtlSumOptimalMin": 500, "wtlSumOptimalMax": 1000}
    loads = [
        {**load, "dayId": "2026-12-04", "currnetDayTrainLoad": 0, "wtlSum": 700},
        {**load, "dayId": "2026-12-05", "currnetDayTrainLoad": -1, "wtlSum": -1},
    ]
    assert metrics.daily_training_load(loads) == [{"day": "2026-12-04", "value": 0}]
    assert metrics.weekly_training_load(loads) == [
        {"day": "2026-12-04", "value": 700, "optimalMin": 500, "optimalMax": 1000}
    ]


def test_daily_spo2_averages_valid_spot_checks_per_local_day():
    def spot_check(timestamp_ms: int, spo2: int) -> dict:
        return {"timestamp": timestamp_ms, "extra": json.dumps({"spo2": spo2})}

    checks = [
        spot_check(local_ms("2026-12-04 08:00"), 96),
        spot_check(local_ms("2026-12-04 09:00"), 97),
        spot_check(local_ms("2026-12-04 10:00"), 0),
        spot_check(local_ms("2026-12-05 08:00"), 98),
    ]
    assert metrics.daily_average(metrics.spo2(checks)) == [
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
    assert metrics.daily_average(metrics.stress([record]), since) == [
        {"day": "2026-12-04", "value": 25},
        {"day": "2026-12-05", "value": 40},
    ]


def test_baselines_come_from_the_readiness_records_and_skip_missing_ones():
    readiness = [
        {"timestamp": str(local_ms("2026-12-04 00:00")), "hrvBaseline": "35", "rhrBaseline": "72"},
        {"timestamp": str(local_ms("2026-12-05 00:00")), "hrvBaseline": "255", "rhrBaseline": "255"},
    ]
    assert metrics.daily_hrv_baseline(readiness) == [{"day": "2026-12-04", "value": 35}]
    assert metrics.daily_resting_heart_rate_baseline(readiness) == [{"day": "2026-12-04", "value": 72}]
