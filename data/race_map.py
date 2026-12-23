import math

import numpy as np
import pandas as pd

from charts.theme import get_driver_color
from config import RACE_MAP_MAX_LAP_RANGE
from data.loader import (
    load_race_lap_location,
    load_session_positions,
    load_session_results,
)

MAX_LAP_WINDOW_SECONDS = 240.0
DEFAULT_FIRST_LAP_SECONDS = 100.0
DEFAULT_LAP_SECONDS = 95.0
MIN_CLEAN_LAP_POINTS = 40
MIN_OUTLINE_POINTS = 20
MAX_OUTLINE_POINTS = 250
MIN_FROZEN_POINTS = 4
MIN_STOP_SECONDS = 10.0
MIN_CAR_MOVEMENT = 50.0
MAX_FRAMES = 900
REDUCED_FRAMES = 600


def get_laps_with_start_times(session):
    df = session.laps.copy()
    df["StartTime"] = pd.to_datetime(df["DateStart"], errors="coerce", utc=True, format="ISO8601")
    return df


def get_median_lap_time(df, lap_num):
    lap_times = df[(df["LapNumber"] == lap_num) & (df["LapTime"] > 0)]["LapTime"]
    if lap_times.empty:
        return None
    return float(lap_times.median())


def get_lap_start_times(df):
    start_times = {}
    for lap_num, group in df.groupby("LapNumber"):
        valid_starts = group["StartTime"].dropna()
        if not valid_starts.empty:
            start_times[int(lap_num)] = valid_starts.min()

    if 1 not in start_times and 2 in start_times:
        first_lap_time = get_median_lap_time(df, 1)
        if first_lap_time is None:
            first_lap_time = DEFAULT_FIRST_LAP_SECONDS
        start_times[1] = start_times[2] - pd.Timedelta(seconds=first_lap_time)

    return start_times


def build_lap_windows(session):
    if session.laps.empty:
        return {}, 0

    df = get_laps_with_start_times(session).dropna(subset=["LapNumber"])
    if df.empty:
        return {}, 0

    df["LapNumber"] = df["LapNumber"].astype(int)
    total_laps = int(df["LapNumber"].max())
    start_times = get_lap_start_times(df)

    windows = {}
    for lap_num in range(1, total_laps + 1):
        start_time = start_times.get(lap_num)
        if start_time is None:
            continue

        latest_end = start_time + pd.Timedelta(seconds=MAX_LAP_WINDOW_SECONDS)
        next_start = start_times.get(lap_num + 1)
        if next_start is not None and next_start > start_time:
            end_time = next_start
        else:
            median_time = get_median_lap_time(df, lap_num)
            duration = DEFAULT_LAP_SECONDS if median_time is None else median_time + 3.0
            end_time = start_time + pd.Timedelta(seconds=duration)

        windows[lap_num] = (start_time, min(end_time, latest_end))

    return windows, total_laps


def build_driver_roster(session):
    codes = []
    for result in load_session_results(session):
        if result["driver"] not in codes:
            codes.append(result["driver"])

    if not session.laps.empty:
        for code in sorted(session.laps["Driver"].dropna().unique()):
            if code not in codes:
                codes.append(code)

    teams_seen = set()
    roster = []
    for code in codes:
        team = session.driver_teams.get(code, "")
        roster.append(
            {
                "code": code,
                "team": team,
                "color": get_driver_color(code, session),
                "is_second_car": team in teams_seen,
            }
        )
        if team:
            teams_seen.add(team)

    return roster


def get_race_map_metadata(session):
    windows, total_laps = build_lap_windows(session)
    return {
        "total_laps": total_laps,
        "drivers": build_driver_roster(session),
        "lap_windows": windows,
    }


def format_race_clock(seconds, show_tenths=False):
    if show_tenths:
        total_tenths = max(0, round(seconds * 10))
        minutes, remaining_tenths = divmod(total_tenths, 600)
        secs, tenths = divmod(remaining_tenths, 10)
        return f"{minutes:02d}:{secs:02d}.{tenths}"

    total_seconds = max(0, round(seconds))
    minutes, secs = divmod(total_seconds, 60)
    return f"{minutes:02d}:{secs:02d}"


def find_clean_lap(session, locations, start_lap, end_lap):
    laps = get_laps_with_start_times(session)
    laps = laps[
        (laps["LapNumber"] >= start_lap)
        & (laps["LapNumber"] <= end_lap)
        & (laps["LapTime"] > 0)
        & (laps["StartTime"].notna())
    ]

    laps_without_pit = laps[~laps["IsPitOutLap"].fillna(False).astype(bool)]
    if not laps_without_pit.empty:
        laps = laps_without_pit

    for _, lap in laps.sort_values("LapTime").iterrows():
        lap_time = float(lap["LapTime"])
        lap_end = lap["StartTime"] + pd.Timedelta(seconds=lap_time)
        points = locations[
            (locations["Driver"] == lap["Driver"])
            & (locations["Date"] >= lap["StartTime"])
            & (locations["Date"] <= lap_end)
        ].sort_values("Date")

        if len(points) < MIN_CLEAN_LAP_POINTS:
            continue

        recorded_time = (points["Date"].iloc[-1] - points["Date"].iloc[0]).total_seconds()
        if recorded_time >= lap_time * 0.85:
            return points

    return None


def find_driver_with_most_points(locations, window):
    in_window = locations[(locations["Date"] >= window[0]) & (locations["Date"] <= window[1])]
    best_points = None
    for _, points in in_window.groupby("Driver"):
        if best_points is None or len(points) > len(best_points):
            best_points = points

    if best_points is None:
        return None
    return best_points.sort_values("Date")


def build_track_outline(points):
    step = max(1, len(points) // MAX_OUTLINE_POINTS)
    track_x = points["X"].to_numpy(dtype=float)[::step].tolist()
    track_y = points["Y"].to_numpy(dtype=float)[::step].tolist()

    gap = math.hypot(track_x[-1] - track_x[0], track_y[-1] - track_y[0])
    track_size = max(max(track_x) - min(track_x), max(track_y) - min(track_y))
    if track_size > 0 and gap < track_size * 0.15:
        track_x.append(track_x[0])
        track_y.append(track_y[0])

    return {
        "x": track_x,
        "y": track_y,
        "start_x": track_x[0],
        "start_y": track_y[0],
    }


def get_track_outline(session, locations, start_lap, end_lap, fallback_window):
    points = find_clean_lap(session, locations, start_lap, end_lap)
    if points is None:
        points = find_driver_with_most_points(locations, fallback_window)

    if points is None or len(points) < MIN_OUTLINE_POINTS:
        raise ValueError("Not enough track coordinates to draw the circuit layout.")
    return build_track_outline(points)


def find_current_lap(current_time, windows, start_lap, end_lap):
    current_lap = start_lap
    for lap_num in range(start_lap, end_lap + 1):
        if lap_num in windows and windows[lap_num][0] < current_time:
            current_lap = lap_num
    return current_lap


def get_top3_by_frame(session, time_grid, race_start, fallback_top3):
    try:
        positions_df = load_session_positions(session)
    except RuntimeError:
        positions_df = pd.DataFrame()

    if positions_df.empty:
        return [fallback_top3] * len(time_grid)

    updates = positions_df.sort_values("Date")[["Date", "Driver", "Position"]].to_dict("records")
    driver_positions = {}
    top3_by_frame = []
    next_update = 0

    for seconds in time_grid:
        current_time = race_start + pd.Timedelta(seconds=float(seconds))
        while next_update < len(updates) and updates[next_update]["Date"] <= current_time:
            update = updates[next_update]
            driver_positions[update["Driver"]] = int(update["Position"])
            next_update += 1

        top3 = list(fallback_top3)
        for code, position in driver_positions.items():
            if 1 <= position <= 3:
                top3[position - 1] = code
        top3_by_frame.append(top3)

    return top3_by_frame


def get_drivers_still_racing(session, end_lap):
    later_laps = session.laps[session.laps["LapNumber"] > end_lap]
    return set(later_laps["Driver"])


def clean_frozen_gps(driver_df, is_still_racing):
    if len(driver_df) < 6:
        return driver_df

    xs = driver_df["X"].to_numpy(dtype=float)
    ys = driver_df["Y"].to_numpy(dtype=float)
    dates = driver_df["Date"].tolist()
    keep = [True] * len(driver_df)

    i = 1
    while i < len(xs):
        if xs[i] == xs[i - 1] and ys[i] == ys[i - 1]:
            run_start = i - 1
            while i < len(xs) and xs[i] == xs[run_start] and ys[i] == ys[run_start]:
                i += 1
            stopped_seconds = (dates[i - 1] - dates[run_start]).total_seconds()
            if i < len(xs):
                is_real_stop = stopped_seconds >= MIN_STOP_SECONDS
            else:
                is_real_stop = is_still_racing
            if run_start > 5 and i - run_start >= MIN_FROZEN_POINTS and not is_real_stop:
                for frozen_index in range(run_start + 1, i):
                    keep[frozen_index] = False
        else:
            i += 1

    return driver_df[keep]


def has_moved(driver_df):
    x_distance = driver_df["X"].max() - driver_df["X"].min()
    y_distance = driver_df["Y"].max() - driver_df["Y"].min()
    return x_distance >= MIN_CAR_MOVEMENT or y_distance >= MIN_CAR_MOVEMENT


def get_car_path(driver_df, time_grid, race_start, start_lap):
    recorded_times = (driver_df["Date"] - race_start).dt.total_seconds().to_numpy(dtype=float)
    x_values = np.interp(time_grid, recorded_times, driver_df["X"].to_numpy(dtype=float))
    y_values = np.interp(time_grid, recorded_times, driver_df["Y"].to_numpy(dtype=float))

    if start_lap == 1 and recorded_times[0] < 15.0:
        visible_from = -1.0
    else:
        visible_from = recorded_times[0] - 2.0
    visible_until = recorded_times[-1] + 5.0

    return {
        "x": [round(float(x), 1) for x in x_values],
        "y": [round(float(y), 1) for y in y_values],
        "visible": [bool(visible_from <= seconds <= visible_until) for seconds in time_grid],
    }


def build_cars(roster, locations, time_grid, race_start, start_lap, still_racing):
    cars = []
    for driver in roster:
        driver_df = locations[locations["Driver"] == driver["code"]].sort_values("Date")
        if driver_df.empty or not has_moved(driver_df):
            continue

        driver_df = clean_frozen_gps(driver_df, driver["code"] in still_racing)
        car = get_car_path(driver_df, time_grid, race_start, start_lap)
        car["driver"] = driver
        cars.append(car)
    return cars


def check_lap_range(start_lap, end_lap, total_laps, windows):
    if start_lap < 1 or end_lap > total_laps or start_lap > end_lap:
        raise ValueError(f"Please choose a valid lap range between 1 and {total_laps}.")

    if end_lap - start_lap + 1 > RACE_MAP_MAX_LAP_RANGE:
        raise ValueError(
            f"Please select at most {RACE_MAP_MAX_LAP_RANGE} laps at a time so playback stays smooth."
        )

    for lap_num in (start_lap, end_lap):
        if lap_num not in windows:
            raise ValueError(f"Lap {lap_num} has no timing data. Please choose a different lap.")


def load_locations(session, windows, start_lap, end_lap):
    lap_locations = []
    for lap_num in range(start_lap, end_lap + 1):
        if lap_num not in windows:
            continue
        start_time, end_time = windows[lap_num]
        location_df = load_race_lap_location(session, lap_num, start_time, end_time)
        if not location_df.empty:
            lap_locations.append(location_df)

    if not lap_locations:
        raise ValueError("No track position data is available for the selected laps.")

    locations = pd.concat(lap_locations, ignore_index=True)
    return locations.sort_values("Date").drop_duplicates(subset=["Driver", "Date"], keep="last")


def get_recorded_times(lap_times, time_step):
    times = np.arange(0.0, lap_times[-1][1] + 0.01, time_step)
    has_data = np.zeros(len(times), dtype=bool)
    for lap_start, lap_end in lap_times:
        has_data |= (times >= lap_start) & (times <= lap_end + 0.01)
    return times[has_data]


def build_time_grid(windows, start_lap, end_lap, speed_multiplier):
    race_start = windows[start_lap][0]
    lap_times = []
    for lap_num in range(start_lap, end_lap + 1):
        if lap_num in windows:
            lap_start, lap_end = windows[lap_num]
            lap_times.append(
                ((lap_start - race_start).total_seconds(), (lap_end - race_start).total_seconds())
            )
    total_seconds = sum(lap_end - lap_start for lap_start, lap_end in lap_times)

    speed = float(speed_multiplier or 4)
    if speed >= 8:
        time_step = 2.0
    elif speed >= 4 or total_seconds > 520.0:
        time_step = 1.0
    else:
        time_step = 0.5

    time_grid = get_recorded_times(lap_times, time_step)
    if len(time_grid) > MAX_FRAMES:
        time_step = round(total_seconds / REDUCED_FRAMES, 1)
        time_grid = get_recorded_times(lap_times, time_step)
    return time_grid, time_step


def get_fallback_top3(cars):
    codes = [car["driver"]["code"] for car in cars[:3]]
    while len(codes) < 3:
        codes.append("-")
    return codes


def get_leader_position(cars, leader_code, frame, track):
    for car in cars:
        if car["driver"]["code"] == leader_code:
            return car["x"][frame], car["y"][frame]
    return track["start_x"], track["start_y"]


def calculate_bounds(track, cars):
    all_x = list(track["x"])
    all_y = list(track["y"])
    for car in cars:
        for x, y, is_visible in zip(car["x"], car["y"], car["visible"]):
            if is_visible:
                all_x.append(x)
                all_y.append(y)

    x_min, x_max = min(all_x), max(all_x)
    y_min, y_max = min(all_y), max(all_y)
    width = (x_max - x_min) or 1000.0
    height = (y_max - y_min) or 1000.0

    return {
        "x_min": x_min - width * 0.06,
        "x_max": x_max + width * 0.06,
        "y_min": y_min - height * 0.06,
        "y_max": y_max + height * 0.13,
        "hud_x": (x_min + x_max) / 2.0,
        "hud_y": y_max + height * 0.085,
    }


def add_frame(data, frame, seconds, cars, windows):
    race_start = windows[data["start_lap"]][0]
    current_time = race_start + pd.Timedelta(seconds=seconds)
    current_lap = find_current_lap(current_time, windows, data["start_lap"], data["end_lap"])

    visible = [car["visible"][frame] for car in cars]
    active_count = sum(visible)
    leader_code = data["leader_codes"][frame]
    leader_x, leader_y = get_leader_position(cars, leader_code, frame, data["track"])
    clock = format_race_clock(seconds, show_tenths=data["dt_step"] < 1.0)

    data["frames_x"].append([car["x"][frame] for car in cars])
    data["frames_y"].append([car["y"][frame] for car in cars])
    data["frames_visible"].append(visible)
    data["frame_active_counts"].append(active_count)
    data["frame_laps"].append(current_lap)
    data["leader_x"].append(leader_x)
    data["leader_y"].append(leader_y)
    data["frame_labels"].append(
        f"Lap {current_lap} / {data['total_laps']} · {clock} · P1: {leader_code} · Active: {active_count}"
    )


def get_race_map_data(session, start_lap, end_lap, speed_multiplier=4):
    metadata = get_race_map_metadata(session)
    total_laps = metadata["total_laps"]
    windows = metadata["lap_windows"]
    if not windows:
        raise ValueError("No lap timing data is available for this session.")

    start_lap = int(start_lap)
    end_lap = int(end_lap)
    check_lap_range(start_lap, end_lap, total_laps, windows)

    locations = load_locations(session, windows, start_lap, end_lap)
    track = get_track_outline(session, locations, start_lap, end_lap, windows[start_lap])

    race_start = windows[start_lap][0]
    time_grid, time_step = build_time_grid(windows, start_lap, end_lap, speed_multiplier)

    still_racing = get_drivers_still_racing(session, end_lap)
    cars = build_cars(
        metadata["drivers"], locations, time_grid, race_start, start_lap, still_racing
    )
    top3_by_frame = get_top3_by_frame(session, time_grid, race_start, get_fallback_top3(cars))

    data = {
        "start_lap": start_lap,
        "end_lap": end_lap,
        "total_laps": total_laps,
        "dt_step": time_step,
        "frame_labels": [],
        "frame_laps": [],
        "leader_codes": [top3[0] for top3 in top3_by_frame],
        "p2_codes": [top3[1] for top3 in top3_by_frame],
        "p3_codes": [top3[2] for top3 in top3_by_frame],
        "leader_x": [],
        "leader_y": [],
        "drivers": [car["driver"] for car in cars],
        "frames_x": [],
        "frames_y": [],
        "frames_visible": [],
        "frame_active_counts": [],
        "track": track,
        "bounds": calculate_bounds(track, cars),
    }

    for frame, seconds in enumerate(time_grid):
        add_frame(data, frame, float(seconds), cars, windows)
    return data
