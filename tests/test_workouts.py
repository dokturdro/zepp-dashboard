from zepp_dashboard import workouts


def history_item(**overrides) -> dict:
    item = {
        "trackid": "1796468703",
        "source": "run.10486017.huami.com",
        "type": 211,
        "run_time": "704",
        "dis": "2773.0",
        "avg_heart_rate": "130.0",
        "max_heart_rate": 153,
        "calorie": "134.0",
        "heart_range": "0,87;0,104;0,121;29,139;529,156;26,174",
    }
    return {**item, **overrides}


def test_summary_converts_zepp_strings_and_names_the_type():
    assert workouts.summary(history_item()) == {
        "trackId": "1796468703",
        "source": "run.10486017.huami.com",
        "type": "Road bike",
        "start": 1796468703,
        "durationSeconds": 704,
        "distanceMeters": 2773,
        "avgHeartRate": 130,
        "maxHeartRate": 153,
        "calories": 134,
        "heartRateZones": [
            {"minBpm": 0, "seconds": 0},
            {"minBpm": 87, "seconds": 0},
            {"minBpm": 104, "seconds": 0},
            {"minBpm": 121, "seconds": 29},
            {"minBpm": 139, "seconds": 529},
            {"minBpm": 156, "seconds": 26},
        ],
    }


def test_unknown_types_are_labelled_with_their_code():
    assert workouts.summary(history_item(type=85))["type"] == "Other (85)"


def test_heart_rate_accumulates_deltas_and_treats_empty_time_delta_as_one_second():
    detail = {"heart_rate": "1,102;0,0;,-1;3,5"}
    assert workouts.heart_rate(detail) == [
        {"elapsed": 1, "value": 102},
        {"elapsed": 1, "value": 102},
        {"elapsed": 2, "value": 101},
        {"elapsed": 5, "value": 106},
    ]


def test_heart_rate_is_empty_for_workouts_without_heart_rate_data():
    assert workouts.heart_rate({"heart_rate": ""}) == []
