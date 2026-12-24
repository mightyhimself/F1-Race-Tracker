import numpy as np
import pandas as pd

from data.loader import (
    get_classified_drivers,
    load_lap_car_data,
    load_lap_location,
    parse_utc_timestamp,
)

DISTANCE_POINTS = 500
NUM_SECTORS = 25
MIN_CAR_POINTS = 5
MIN_LOCATION_POINTS = 10
MIN_LAP_DISTANCE = 100.0


def format_laptime(seconds):
    if seconds is None or pd.isna(seconds):
        return "-"
    total_ms = round(float(seconds) * 1000)
    if total_ms <= 0:
        return "-"
    minutes, rem_ms = divmod(total_ms, 60000)
    secs, ms = divmod(rem_ms, 1000)
    return f"{minutes}:{secs:02d}.{ms:03d}"


def get_driver_order(session, valid_drivers):
    classified = [code for code in get_classified_drivers(session) if code in valid_drivers]

    remaining = []
    for code, info in valid_drivers.items():
        if code not in classified:
            remaining.append((info["fastest_lap_time"], code))
    remaining.sort()

    return classified + [code for _, code in remaining]


def build_valid_laps(rows):
    lap_starts = {}
    for row in rows:
        start_time = parse_utc_timestamp(row.get("DateStart"))
        if start_time is not None:
            lap_starts[int(row["LapNumber"])] = start_time

    valid_laps = []
    for row in rows:
        lap_num = int(row["LapNumber"])
        lap_time = row.get("LapTime")
        if pd.isna(lap_time) or lap_time <= 0:
            continue

        lap_time = float(lap_time)
        start_time = lap_starts.get(lap_num)

        # Lap 1 sometimes misses date_start, so estimate it from lap 2
        if start_time is None and (lap_num + 1) in lap_starts:
            start_time = lap_starts[lap_num + 1] - pd.Timedelta(seconds=lap_time)

        if start_time is None:
            continue

        end_time = start_time + pd.Timedelta(seconds=lap_time)
        valid_laps.append(
            {
                "lap_number": lap_num,
                "lap_time": lap_time,
                "lap_time_str": format_laptime(lap_time),
                "start_dt": start_time,
                "end_dt": end_time,
            }
        )

    return valid_laps


def get_drivers_and_laps(session):
    if session.laps.empty:
        return {"drivers": [], "by_code": {}}

    df = session.laps.dropna(subset=["Driver", "DriverNumber", "LapNumber"])
    by_code = {}

    for driver_code, group in df.groupby("Driver"):
        rows = group.sort_values("LapNumber").to_dict("records")
        valid_laps = build_valid_laps(rows)
        if not valid_laps:
            continue

        fastest = valid_laps[0]
        for lap in valid_laps[1:]:
            if lap["lap_time"] < fastest["lap_time"]:
                fastest = lap

        by_code[driver_code] = {
            "code": driver_code,
            "number": int(rows[0]["DriverNumber"]),
            "team": rows[0]["Team"],
            "fastest_lap_num": fastest["lap_number"],
            "fastest_lap_time": fastest["lap_time"],
            "fastest_lap_str": fastest["lap_time_str"],
            "laps": valid_laps,
        }

    ordered_codes = get_driver_order(session, by_code)
    drivers_list = [by_code[code] for code in ordered_codes]
    return {"drivers": drivers_list, "by_code": by_code}


def find_lap(laps, lap_number):
    for lap in laps:
        if lap["lap_number"] == lap_number:
            return lap
    return None


def pick_lap(driver, lap_choice):
    fastest_lap = find_lap(driver["laps"], driver["fastest_lap_num"])
    try:
        chosen_lap = find_lap(driver["laps"], int(lap_choice))
    except (TypeError, ValueError):
        return fastest_lap
    return chosen_lap or fastest_lap


def add_elapsed_time(df, lap_start, required_columns):
    df = df.copy()
    df["Elapsed"] = (df["Date"] - lap_start).dt.total_seconds()
    df = df.dropna(subset=["Elapsed"] + required_columns).sort_values("Elapsed")
    return df.drop_duplicates(subset=["Elapsed"], keep="last")


def calculate_distance(times, speeds):
    distances = [0.0]
    total_distance = 0.0
    # Convert km/h to m/s and accumulate distance step by step
    for i in range(1, len(times)):
        seconds = times[i] - times[i - 1]
        meters_per_second = speeds[i - 1] / 3.6
        total_distance += meters_per_second * seconds
        distances.append(total_distance)
    return np.array(distances, dtype=float)


def build_lap_telemetry(car_df, lap_start, lap_time):
    if car_df.empty:
        raise ValueError("No car telemetry data is available for the selected lap.")

    df = add_elapsed_time(car_df, lap_start, ["Speed"])
    if len(df) < MIN_CAR_POINTS:
        raise ValueError("Telemetry data is incomplete for the selected lap.")

    recorded_times = df["Elapsed"].to_numpy(dtype=float)
    speed = df["Speed"].to_numpy(dtype=float)
    throttle = df["Throttle"].fillna(0.0).to_numpy(dtype=float)
    brake_raw = df["Brake"].fillna(0.0).to_numpy(dtype=float)
    brake = np.where(brake_raw > 0, 1.0, 0.0)
    gear = df["Gear"].fillna(0.0).to_numpy(dtype=float)

    times_inside_lap = recorded_times[(recorded_times > 0.0) & (recorded_times < lap_time)]
    lap_times = np.concatenate(([0.0], times_inside_lap, [lap_time]))
    lap_speed = np.interp(lap_times, recorded_times, speed)
    distance = calculate_distance(lap_times, lap_speed)

    if len(lap_times) < MIN_CAR_POINTS or distance[-1] <= MIN_LAP_DISTANCE:
        raise ValueError("Telemetry data is incomplete for the selected lap.")

    return {
        "time": lap_times,
        "distance": distance,
        "speed": lap_speed,
        "throttle": np.interp(lap_times, recorded_times, throttle),
        "brake": np.interp(lap_times, recorded_times, brake),
        "gear": np.interp(lap_times, recorded_times, gear),
    }


def resample_by_distance(telemetry, common_distance, track_length):
    # Stretch/shrink lap distance so both drivers align on the same track length
    scale = track_length / telemetry["distance"][-1]
    distance = telemetry["distance"] * scale

    brake = np.interp(common_distance, distance, telemetry["brake"])
    gear = np.interp(common_distance, distance, telemetry["gear"])

    return {
        "time": np.interp(common_distance, distance, telemetry["time"]),
        "speed": np.interp(common_distance, distance, telemetry["speed"]),
        "throttle": np.interp(common_distance, distance, telemetry["throttle"]),
        "brake": np.where(brake >= 0.5, 1, 0),
        "gear": np.round(gear).astype(int),
    }


def min_gear(gears):
    if len(gears) == 0:
        return 0
    positive_gears = gears[gears > 0]
    if len(positive_gears) > 0:
        return int(np.min(positive_gears))
    return int(np.min(gears))


def build_track_xy(location_df, lap_start, times):
    if len(location_df) < MIN_LOCATION_POINTS:
        return None, None

    df = add_elapsed_time(location_df, lap_start, ["X", "Y"])
    if len(df) < MIN_LOCATION_POINTS:
        return None, None

    recorded_times = df["Elapsed"].to_numpy(dtype=float)
    track_x = np.interp(times, recorded_times, df["X"].to_numpy(dtype=float))
    track_y = np.interp(times, recorded_times, df["Y"].to_numpy(dtype=float))
    return track_x, track_y


def get_sector_stats(driver_data, start, end):
    stop = end + 1
    return {
        "time": float(driver_data["time"][end] - driver_data["time"][start]),
        "speed": round(float(np.mean(driver_data["speed"][start:stop]))),
        "throttle": round(float(np.mean(driver_data["throttle"][start:stop]))),
        "brake": round(float(np.mean(driver_data["brake"][start:stop])) * 100),
        "gear": min_gear(driver_data["gear"][start:stop]),
    }


def build_micro_sectors(common_distance, driver1_data, driver2_data, track_x, track_y):
    edges = np.linspace(0, len(common_distance) - 1, NUM_SECTORS + 1).astype(int)
    lap_delta = driver2_data["time"] - driver1_data["time"]
    segments = []
    d1_sectors = 0
    d2_sectors = 0

    for sector_num in range(1, NUM_SECTORS + 1):
        start = edges[sector_num - 1]
        end = edges[sector_num]
        stats1 = get_sector_stats(driver1_data, start, end)
        stats2 = get_sector_stats(driver2_data, start, end)

        if stats1["time"] <= stats2["time"]:
            winner = 1
            d1_sectors += 1
        else:
            winner = 2
            d2_sectors += 1

        segments.append(
            {
                "sector_num": sector_num,
                "start_m": round(float(common_distance[start])),
                "end_m": round(float(common_distance[end])),
                "x": track_x[start:end + 1].tolist(),
                "y": track_y[start:end + 1].tolist(),
                "winner": winner,
                "gain": abs(stats2["time"] - stats1["time"]),
                "lap_delta": float(lap_delta[end]),
                "d1_avg_speed": stats1["speed"],
                "d2_avg_speed": stats2["speed"],
                "d1_avg_throttle": stats1["throttle"],
                "d2_avg_throttle": stats2["throttle"],
                "d1_brake_pct": stats1["brake"],
                "d2_brake_pct": stats2["brake"],
                "d1_min_gear": stats1["gear"],
                "d2_min_gear": stats2["gear"],
            }
        )

    return {
        "segments": segments,
        "d1_sectors": d1_sectors,
        "d2_sectors": d2_sectors,
        "start_x": float(track_x[0]),
        "start_y": float(track_y[0]),
    }


def load_driver_telemetry(session, driver, lap):
    car_df = load_lap_car_data(
        session, driver["number"], lap["start_dt"], lap["end_dt"], lap["lap_number"]
    )
    return build_lap_telemetry(car_df, lap["start_dt"], lap["lap_time"])


def load_track_position(session, driver, lap, times):
    location_df = load_lap_location(
        session, driver["number"], lap["start_dt"], lap["end_dt"], lap["lap_number"]
    )
    return build_track_xy(location_df, lap["start_dt"], times)


def get_head_to_head_data(session, driver1_code, lap1_choice, driver2_code, lap2_choice):
    drivers = get_drivers_and_laps(session)["by_code"]
    if driver1_code not in drivers or driver2_code not in drivers:
        raise ValueError("Selected drivers do not have timed laps in this session.")

    driver1 = drivers[driver1_code]
    driver2 = drivers[driver2_code]
    lap1 = pick_lap(driver1, lap1_choice)
    lap2 = pick_lap(driver2, lap2_choice)

    telemetry1 = load_driver_telemetry(session, driver1, lap1)
    telemetry2 = load_driver_telemetry(session, driver2, lap2)

    track_length = (telemetry1["distance"][-1] + telemetry2["distance"][-1]) / 2.0
    common_distance = np.linspace(0.0, track_length, DISTANCE_POINTS)
    driver1_data = resample_by_distance(telemetry1, common_distance, track_length)
    driver2_data = resample_by_distance(telemetry2, common_distance, track_length)

    track_x, track_y = load_track_position(session, driver1, lap1, driver1_data["time"])
    if track_x is None:
        track_x, track_y = load_track_position(session, driver2, lap2, driver2_data["time"])

    micro_sectors = None
    if track_x is not None:
        micro_sectors = build_micro_sectors(
            common_distance, driver1_data, driver2_data, track_x, track_y
        )

    time_difference = lap2["lap_time"] - lap1["lap_time"]
    if abs(time_difference) < 0.0005:
        faster_driver = 0
    elif time_difference > 0:
        faster_driver = 1
    else:
        faster_driver = 2

    return {
        "micro_sectors": micro_sectors,
        "track_length_m": round(float(track_length)),
        "d1_code": driver1["code"],
        "d1_team": driver1["team"],
        "d1_lap_num": lap1["lap_number"],
        "d1_lap_str": lap1["lap_time_str"],
        "d1_top_speed": round(float(np.max(driver1_data["speed"]))),
        "d2_code": driver2["code"],
        "d2_team": driver2["team"],
        "d2_lap_num": lap2["lap_number"],
        "d2_lap_str": lap2["lap_time_str"],
        "d2_top_speed": round(float(np.max(driver2_data["speed"]))),
        "faster_driver": faster_driver,
        "gap_str": f"{abs(time_difference):.3f}s",
    }
