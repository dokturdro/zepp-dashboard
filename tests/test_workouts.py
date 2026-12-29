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
        "min_heart_rate": 88,
        "pause_time": "-1",
        "exercise_load": 41,
        "te": 24,
        "anaerobic_te": 0,
        "altitude_ascend": 49,
        "altitude_descend": 60,
        "average_power": -1.0,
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
        "minHeartRate": 88,
        "calories": 134,
        "pauseSeconds": None,
        "load": 41,
        "aerobicEffect": 2.4,
        "anaerobicEffect": 0,
        "ascentMeters": 49,
        "descentMeters": 60,
        "avgPower": None,
        "maxPower": None,
        "reps": None,
        "heartRateZones": [
            {"minBpm": 0, "seconds": 0},
            {"minBpm": 88, "seconds": 0},
            {"minBpm": 105, "seconds": 0},
            {"minBpm": 122, "seconds": 29},
            {"minBpm": 140, "seconds": 529},
            {"minBpm": 157, "seconds": 26},
        ],
    }


def test_unknown_types_are_labelled_with_their_code():
    assert workouts.summary(history_item(type=999))["type"] == "Other (999)"


def test_repetitions_add_up_all_groups():
    groups = '[{"actionType":0,"count":12},{"actionType":0,"count":10}]'
    assert workouts.summary(history_item(strength_training_group=groups))["reps"] == 22


def test_speed_and_altitude_convert_units_and_skip_missing_altitude():
    detail = {"speed": "1,1.5;2,10", "time_delta_altitude": "3,-2000000;1,4679;"}
    assert workouts.speed(detail) == [{"elapsed": 1, "value": 5.4}, {"elapsed": 3, "value": 36.0}]
    assert workouts.altitude(detail) == [{"elapsed": 4, "value": 46.8}]
    assert workouts.power(detail) == []


def test_time_in_zones_includes_the_lower_bound_and_skips_pauses():
    readings = [(0, 90), (1, 99), (2, 100), (62, 100), (65, 119), (66, 120)]
    series = [{"elapsed": elapsed, "value": bpm} for elapsed, bpm in readings]
    assert workouts.time_in_zones(series, [0, 100, 120]) == [
        {"minBpm": 0, "seconds": 1},
        {"minBpm": 100, "seconds": 4},
        {"minBpm": 120, "seconds": 1},
    ]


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
