"""Workout list and per-workout series decoded from raw Zepp cloud records."""

from zepp_dashboard.metrics import Series
from zepp_dashboard.zepp_api import JsonObject

# Zepp's numeric sport types, named after what they are in this account's history.
WORKOUT_TYPES = {
    209: "Commute",
    52: "Strength training",
    211: "Road bike",
    47: "MTB",
    6: "Walk",
}


def type_name(code: int) -> str:
    return WORKOUT_TYPES.get(code, f"Other ({code})")


def summary(item: JsonObject) -> dict[str, str | int | Series]:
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
        "calories": round(float(item["calorie"])),
        "heartRateZones": heart_rate_zones(item),
    }


def heart_rate_zones(item: JsonObject) -> Series:
    """Decode `heart_range`: six "seconds,upperBpm" pairs, Zepp's moving time per zone.

    The bounds are 50/60/.../100% of the profile's max heart rate. A zone holds the time below
    its bound and at or above the previous one; the last holds everything from the 90% bound up.
    """
    pairs = [pair.split(",") for pair in item["heart_range"].split(";")]
    lower_bounds = [0] + [int(bound) for _, bound in pairs[:-1]]
    return [{"minBpm": lower, "seconds": int(seconds)} for (seconds, _), lower in zip(pairs, lower_bounds)]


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
