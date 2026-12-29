"""Workout list and per-workout series decoded from raw Zepp cloud records."""

import json
from bisect import bisect_right
from itertools import pairwise

from zepp_dashboard.metrics import Series
from zepp_dashboard.zepp_api import JsonObject

# Zepp's numeric sport types, named after what they are in this account's history.
WORKOUT_TYPES = {
    209: "Commute",
    52: "Strength training",
    85: "Strength training",
    211: "Road bike",
    47: "MTB",
    9: "MTB",
    6: "Walk",
}

# What Zepp stores in numeric fields that don't apply to a workout.
NOT_APPLICABLE = {-1, -20000, -274, -361}
NO_ALTITUDE = -2_000_000
# Heart rate is recorded about every second, so longer intervals are pauses.
MAX_READING_INTERVAL_SECONDS = 5


def type_name(code: int) -> str:
    return WORKOUT_TYPES.get(code, f"Other ({code})")


def summary(item: JsonObject) -> dict[str, str | int | float | Series | None]:
    """The list fields of one workout; its track id is the start time in epoch seconds."""
    return {
        "trackId": item["trackid"],
        "source": item["source"],
        "type": type_name(item["type"]),
        "start": int(item["trackid"]),
        "durationSeconds": int(item["run_time"]),
        "distanceMeters": round(float(item["dis"])),
        "avgHeartRate": round(float(item["avg_heart_rate"])),
        "maxHeartRate": item["max_heart_rate"],
        "minHeartRate": _number(item, "min_heart_rate"),
        "calories": round(float(item["calorie"])),
        "pauseSeconds": _number(item, "pause_time"),
        "load": _number(item, "exercise_load"),
        "aerobicEffect": _number(item, "te", 10),
        "anaerobicEffect": _number(item, "anaerobic_te", 10),
        "ascentMeters": _number(item, "altitude_ascend"),
        "descentMeters": _number(item, "altitude_descend"),
        "avgPower": _number(item, "average_power"),
        "maxPower": _number(item, "max_power"),
        "reps": repetitions(item),
        "heartRateZones": heart_rate_zones(item),
    }


def _number(item: JsonObject, field: str, divisor: int = 1) -> int | float | None:
    value = float(item.get(field, -1))
    if value in NOT_APPLICABLE:
        return None
    return round(value) if divisor == 1 else value / divisor


def repetitions(item: JsonObject) -> int | None:
    """Repetitions the watch counted in a strength workout; it doesn't recognize the exercises."""
    groups = json.loads(item.get("strength_training_group") or "[]")
    return sum(group["count"] for group in groups) or None


def heart_rate_zones(item: JsonObject) -> Series:
    """Decode `heart_range`: six "seconds,upperBpm" pairs, Zepp's moving time per zone.

    A zone holds the time above the previous bound up to and including its own; the last also holds
    everything above. By default the bounds are 50/60/.../100% of the profile's max heart rate.
    """
    pairs = [pair.split(",") for pair in item["heart_range"].split(";")]
    lower_bounds = [0] + [int(bound) + 1 for _, bound in pairs[:-1]]
    return [{"minBpm": lower, "seconds": int(seconds)} for (seconds, _), lower in zip(pairs, lower_bounds)]


def time_in_zones(heart_rates: Series, lower_bounds: list[int]) -> Series:
    """Moving time per zone for other bounds than Zepp's; within about 1% of `heart_range` for the same ones."""
    zones = [{"minBpm": bound, "seconds": 0} for bound in lower_bounds]
    for previous, point in pairwise(heart_rates):
        seconds = point["elapsed"] - previous["elapsed"]
        if seconds <= MAX_READING_INTERVAL_SECONDS:
            zones[bisect_right(lower_bounds, point["value"]) - 1]["seconds"] += seconds
    return zones


def heart_rate(detail: JsonObject) -> Series:
    """Decode `heart_rate`: ";"-separated "Δseconds,Δbpm" pairs, where an empty Δseconds means 1."""
    if not detail["heart_rate"]:
        return []
    series: Series = []
    elapsed = bpm = 0
    for pair in detail["heart_rate"].split(";"):
        seconds_delta, bpm_delta = pair.split(",")
        elapsed += int(seconds_delta) if seconds_delta else 1
        bpm += int(bpm_delta)
        series.append({"elapsed": elapsed, "value": bpm})
    return series


def speed(detail: JsonObject) -> Series:
    """Speed in km/h, from m/s."""
    return [{**point, "value": round(point["value"] * 3.6, 1)} for point in _timed_values(detail, "speed")]


def altitude(detail: JsonObject) -> Series:
    """Altitude in meters, from centimeters."""
    points = _timed_values(detail, "time_delta_altitude")
    return [{**point, "value": round(point["value"] / 100, 1)} for point in points if point["value"] != NO_ALTITUDE]


def power(detail: JsonObject) -> Series:
    """Power in watts, for workouts with a power meter."""
    return _timed_values(detail, "power_meter")


def _timed_values(detail: JsonObject, field: str) -> Series:
    """Decode ";"-separated "Δseconds,value" pairs."""
    series: Series = []
    elapsed = 0
    for pair in filter(None, (detail.get(field) or "").split(";")):
        seconds_delta, value = pair.split(",")
        elapsed += int(seconds_delta)
        series.append({"elapsed": elapsed, "value": float(value)})
    return series
