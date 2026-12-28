"""Health series, per day and within a day, decoded from raw Zepp cloud records.

Together with `workouts`, this is everything that knows Zepp's undocumented data formats,
so a format change in the Zepp app should only need fixes in these two modules.
"""

import base64
import json
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime
from statistics import mean

from zepp_dashboard.zepp_api import JsonObject

# Per-minute heart rate bytes: 0 and 254/255 mean "no reading".
HEART_RATE_RANGE = (10, 250)
SPO2_RANGE = (70, 100)
STRESS_RANGE = (1, 100)
# 255 means "no reading".
HRV_RANGE = (1, 254)
SCORE_RANGE = (1, 100)
RESPIRATORY_RATE_RANGE = (4, 60)
SKIN_TEMPERATURE_RANGE = (-254, 254)

SLEEP_STAGES = {4: "light", 5: "deep", 7: "awake", 8: "rem"}
STEP_BIN_MINUTES = 15
MINUTE_MS = 60_000

Series = list[dict[str, str | int | float | None]]


def daily_steps(summaries: list[JsonObject]) -> Series:
    return [{"day": item["date_time"], "value": _summary(item)["stp"]["ttl"]} for item in summaries]


def daily_distance(summaries: list[JsonObject]) -> Series:
    """Kilometres walked and run."""
    return [{"day": item["date_time"], "value": round(_summary(item)["stp"]["dis"] / 1000, 2)} for item in summaries]


def daily_calories(summaries: list[JsonObject]) -> Series:
    """Active calories including workouts, not the day's total; it is never below the workouts' own sum."""
    return [{"day": item["date_time"], "value": _summary(item)["stp"]["cal"]} for item in summaries]


def daily_sleep_hours(summaries: list[JsonObject]) -> Series:
    """Hours asleep in total and per stage, and minutes awake; a day's record holds the night that ended that morning."""
    series: Series = []
    for item in summaries:
        sleep = _summary(item)["slp"]
        stages = {"deep": sleep["dp"], "light": sleep["lt"], "rem": sleep["dt"]}
        if asleep_minutes := sum(stages.values()):
            hours = {stage: round(minutes / 60, 2) for stage, minutes in stages.items()}
            series.append({"day": item["date_time"], "value": round(asleep_minutes / 60, 1), **hours, "awakeMinutes": sleep["wk"]})
    return series


def daily_sleep_score(summaries: list[JsonObject]) -> Series:
    return [
        {"day": item["date_time"], "value": score} for item in summaries if (score := _summary(item)["slp"].get("ss"))
    ]


def daily_nap_minutes(summaries: list[JsonObject]) -> Series:
    """Minutes asleep outside the night's sleep."""
    series: Series = []
    for item in summaries:
        naps = _stages(item, "odd_stage")
        if asleep := sum(nap["end"] - nap["start"] for nap in naps if nap["stage"] != "awake"):
            series.append({"day": item["date_time"], "value": asleep // 60})
    return series


def sleep_stages(item: JsonObject) -> Series:
    """The stages of the night that ended on the record's day, followed by that day's naps."""
    return _stages(item, "stage") + _stages(item, "odd_stage")


def last_night(summaries: list[JsonObject]) -> Series:
    """The stages of the latest night with data, without naps."""
    nights = [stages for item in summaries if (stages := _stages(item, "stage"))]
    return nights[-1] if nights else []


def _stages(item: JsonObject, field: str) -> Series:
    """Decode stages: minutes from the midnight before the record's day, with an inclusive `stop`."""
    reference = _midnight(item) - 24 * 3600
    return [
        {
            "start": reference + stage["start"] * 60,
            "end": reference + (stage["stop"] + 1) * 60,
            "stage": SLEEP_STAGES[stage["mode"]],
        }
        for stage in _summary(item)["slp"].get(field) or []
        if stage["mode"] in SLEEP_STAGES
    ]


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
        midnight = _midnight(item)
        for minute, bpm in enumerate(base64.b64decode(item["data_hr"])):
            timestamp = midnight + minute * 60
            if timestamp >= since and _in_range(bpm, HEART_RATE_RANGE):
                series.append({"timestamp": timestamp, "value": bpm})
    return series


def steps(details: list[JsonObject]) -> Series:
    """Steps per quarter hour from `data`: three bytes per minute from local midnight, the third one steps."""
    series: Series = []
    for item in details:
        midnight = _midnight(item)
        per_minute = base64.b64decode(item["data"])[2::3]
        for minute in range(0, len(per_minute), STEP_BIN_MINUTES):
            count = sum(per_minute[minute : minute + STEP_BIN_MINUTES])
            series.append({"timestamp": midnight + minute * 60, "value": count})
    return series


def spo2(spot_checks: Iterable[JsonObject]) -> Series:
    """SpO2 spot checks (`blood_oxygen` events of subtype `click`)."""
    return _points(((event["timestamp"], json.loads(event["extra"])["spo2"]) for event in spot_checks), SPO2_RANGE)


def stress(stress_days: list[JsonObject]) -> Series:
    """All-day stress; Zepp buckets the records by UTC day, so a local day spans two of them."""
    points = (point for day in stress_days for point in json.loads(day["data"]))
    return _points(((point["time"], point["value"]) for point in points), STRESS_RANGE)


def respiratory_rate(events: list[JsonObject]) -> Series:
    """Breaths per minute, one byte per minute from UTC midnight; mostly measured during sleep."""
    readings = (
        (event["timestamp"] + minute * MINUTE_MS, rate)
        for event in events
        for minute, rate in enumerate(base64.b64decode(event["value"]["measurements"]))
    )
    return _points(readings, RESPIRATORY_RATE_RANGE)


def hrv(events: list[JsonObject]) -> Series:
    """Heart rate variability (RMSSD) samples in ms, also outside sleep; bucketed by UTC day."""
    readings = (
        (event["value"]["startTime"] + sample["s"], sample["hrv"])
        for event in events
        for sample in event["value"]["samples"]
    )
    return _points(readings, HRV_RANGE)


def bio_charge(events: list[JsonObject]) -> Series:
    """BioCharge per minute with its mental and physical parts; the total has gaps the parts don't."""
    return [
        {
            "timestamp": (event["value"]["startTime"] + sample["s"]) // 1000,
            "total": sample["total"] if _in_range(sample["total"], (0, 100)) else None,
            "mental": round(sample["mental"]),
            "physical": round(sample["physical"]),
        }
        for event in events
        for sample in event["value"]["samples"]
    ]


def daily_average(series: Series, since: int = 0) -> Series:
    """Average a series per local day, leaving out points before `since`."""
    by_day: defaultdict[str, list[int]] = defaultdict(list)
    for point in series:
        if point["timestamp"] >= since:
            by_day[_local_day(point["timestamp"])].append(point["value"])
    return [{"day": day, "value": round(mean(values), 1)} for day, values in sorted(by_day.items())]


def daily_readiness(readiness: list[JsonObject]) -> Series:
    return _daily_scores(readiness, "rdnsScore", SCORE_RANGE)


def daily_hrv(readiness: list[JsonObject]) -> Series:
    """Overnight heart rate variability, as the Zepp app shows it."""
    return _daily_scores(readiness, "sleepHRV", HRV_RANGE)


def daily_hrv_baseline(readiness: list[JsonObject]) -> Series:
    """The personal heart rate variability Zepp compares each night with."""
    return _daily_scores(readiness, "hrvBaseline", HRV_RANGE)


def daily_resting_heart_rate_baseline(readiness: list[JsonObject]) -> Series:
    return _daily_scores(readiness, "rhrBaseline", HEART_RATE_RANGE)


def daily_skin_temperature(readiness: list[JsonObject]) -> Series:
    """Overnight deviation from the personal baseline in °C. Zepp doesn't document the unit;
    hundredths of a degree fit the observed range of about ±0.4."""
    scores = _daily_scores(readiness, "skinTempCalibrated", SKIN_TEMPERATURE_RANGE)
    return [{"day": score["day"], "value": score["value"] / 100} for score in scores]


def daily_oxygen_dips(events: list[JsonObject]) -> Series:
    """Oxygen desaturations per hour of sleep (`blood_oxygen` events of subtype `odi`)."""
    return [{"day": _local_day(event["timestamp"] // 1000), "value": round(float(event["odi"]), 1)} for event in events]


def daily_pai(events: list[JsonObject]) -> Series:
    """Zepp's PAI activity score, which adds up the last seven days."""
    return [{"day": _local_day(event["timestamp"] // 1000), "value": round(float(event["totalPai"]))} for event in events]


def daily_training_load(loads: list[JsonObject]) -> Series:
    """Training load per day, where -1 means no data."""
    return [{"day": load["dayId"], "value": load["currnetDayTrainLoad"]} for load in loads if load["currnetDayTrainLoad"] >= 0]


def weekly_training_load(loads: list[JsonObject]) -> Series:
    """Training load of the seven days up to each day, with the range Zepp considers optimal for that sum."""
    return [
        {
            "day": load["dayId"],
            "value": load["wtlSum"],
            "optimalMin": load["wtlSumOptimalMin"],
            "optimalMax": load["wtlSumOptimalMax"],
        }
        for load in loads
        if load["wtlSum"] >= 0
    ]


def weight(records: list[JsonObject]) -> Series:
    """The last weight of each day in kg."""
    ordered = sorted(records, key=lambda record: record["generatedTime"])
    by_day = {_local_day(record["generatedTime"]): round(record["summary"]["weight"], 1) for record in ordered}
    return [{"day": day, "value": value} for day, value in by_day.items()]


def _daily_scores(readiness: list[JsonObject], field: str, valid_range: tuple[int, int]) -> Series:
    """One field of `readiness` events of subtype `watch_score`.

    A re-scored day has several records, oldest first; the last one matches the Zepp app.
    """
    by_day = {_local_day(int(event["timestamp"]) // 1000): int(event[field]) for event in readiness}
    return [{"day": day, "value": value} for day, value in sorted(by_day.items()) if _in_range(value, valid_range)]


def _points(readings: Iterable[tuple[int, int]], valid_range: tuple[int, int]) -> Series:
    """Turn (epoch ms, value) readings into a series of the valid ones."""
    return [
        {"timestamp": timestamp_ms // 1000, "value": value}
        for timestamp_ms, value in readings
        if _in_range(value, valid_range)
    ]


def _summary(item: JsonObject) -> JsonObject:
    return json.loads(base64.b64decode(item["summary"]))


def local_midnight(day: date) -> int:
    return int(datetime.combine(day, datetime.min.time()).timestamp())


def _midnight(item: JsonObject) -> int:
    """Local midnight at the start of a band record's day; the record's own `tz` ignores summer time."""
    return local_midnight(date.fromisoformat(item["date_time"]))


def _in_range(value: int, valid_range: tuple[int, int]) -> bool:
    low, high = valid_range
    return low <= value <= high


def _local_day(timestamp: int) -> str:
    return date.fromtimestamp(timestamp).isoformat()
