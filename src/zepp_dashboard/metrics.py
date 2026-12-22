"""Daily health series decoded from raw Zepp cloud records.

Together with `workouts`, this is everything that knows Zepp's undocumented data formats,
so a format change in the Zepp app should only need fixes in these two modules.
"""

import base64
import json
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from statistics import mean

from zepp_dashboard.zepp_api import JsonObject

# Per-minute heart rate bytes: 0 and 254/255 mean "no reading".
HEART_RATE_RANGE = (10, 250)
SPO2_RANGE = (70, 100)
STRESS_RANGE = (1, 100)
# 255 means "no reading".
HRV_RANGE = (1, 254)

Series = list[dict[str, str | int | float]]


def daily_steps(summaries: list[JsonObject]) -> Series:
    return [{"day": item["date_time"], "value": _summary(item)["stp"]["ttl"]} for item in summaries]


def daily_sleep_hours(summaries: list[JsonObject]) -> Series:
    """Hours asleep in total and per stage; a day's record holds the night that ended that morning."""
    series: Series = []
    for item in summaries:
        sleep = _summary(item)["slp"]
        stages = {"deep": sleep["dp"], "light": sleep["lt"], "rem": sleep["dt"]}
        if asleep_minutes := sum(stages.values()):
            hours = {stage: round(minutes / 60, 2) for stage, minutes in stages.items()}
            series.append({"day": item["date_time"], "value": round(asleep_minutes / 60, 1), **hours})
    return series


def daily_resting_heart_rate(summaries: list[JsonObject]) -> Series:
    return [
        {"day": item["date_time"], "value": rhr}
        for item in summaries
        if (rhr := _summary(item)["slp"].get("rhr"))
    ]


def heart_rate(details: list[JsonObject], since: int) -> Series:
    """Per-minute heart rate from `data_hr`: one byte per minute from the record's local midnight."""
    series: Series = []
    for item in details:
        offset = timezone(timedelta(seconds=int(_summary(item)["tz"])))
        midnight = int(datetime.combine(date.fromisoformat(item["date_time"]), datetime.min.time(), offset).timestamp())
        for minute, bpm in enumerate(base64.b64decode(item["data_hr"])):
            timestamp = midnight + minute * 60
            if timestamp >= since and _in_range(bpm, HEART_RATE_RANGE):
                series.append({"timestamp": timestamp, "value": bpm})
    return series


def daily_spo2(spot_checks: Iterable[JsonObject]) -> Series:
    """Daily average of SpO2 spot checks (`blood_oxygen` events of subtype `click`)."""
    readings = ((event["timestamp"], json.loads(event["extra"])["spo2"]) for event in spot_checks)
    return _daily_average(readings, SPO2_RANGE)


def daily_stress(stress_days: list[JsonObject], since: int) -> Series:
    """Daily average of all-day stress points, regrouped by local day.

    Zepp buckets stress records by UTC day, so records are fetched a day early and
    points before `since` are dropped.
    """
    points = (point for day in stress_days for point in json.loads(day["data"]))
    readings = ((point["time"], point["value"]) for point in points if point["time"] >= since * 1000)
    return _daily_average(readings, STRESS_RANGE)


def daily_hrv(readiness: list[JsonObject]) -> Series:
    """Overnight heart rate variability from `readiness` events of subtype `watch_score`.

    A re-scored day has several records, oldest first; the last one matches the Zepp app's sleep data.
    """
    by_day = {_local_day(int(event["timestamp"])): int(event["sleepHRV"]) for event in readiness}
    return [{"day": day, "value": hrv} for day, hrv in sorted(by_day.items()) if _in_range(hrv, HRV_RANGE)]


def _summary(item: JsonObject) -> JsonObject:
    return json.loads(base64.b64decode(item["summary"]))


def _in_range(value: int, valid_range: tuple[int, int]) -> bool:
    low, high = valid_range
    return low <= value <= high


def _local_day(timestamp_ms: int) -> str:
    return datetime.fromtimestamp(timestamp_ms / 1000).date().isoformat()


def _daily_average(readings: Iterable[tuple[int, int]], valid_range: tuple[int, int]) -> Series:
    """Group (epoch ms, value) readings by local day and average the valid ones."""
    by_day: defaultdict[str, list[int]] = defaultdict(list)
    for timestamp_ms, value in readings:
        if _in_range(value, valid_range):
            by_day[_local_day(timestamp_ms)].append(value)
    return [{"day": day, "value": round(mean(values), 1)} for day, values in sorted(by_day.items())]
