import math

import numpy as np
import pandas as pd

from charts.theme import get_driver_color
from config import RACE_MAP_MAX_LAP_RANGE
from data.loader import (
    get_classified_drivers,
    load_race_lap_location,
    load_session_positions,
    parse_dates,
)

MAX_LAP_WINDOW_SECONDS = 240.0
MAX_FRAMES = 900
REDUCED_FRAMES = 600


def get_median_lap_time(df, lap_num):
    lap_times = df[(df["LapNumber"] == lap_num) & (df["LapTime"] > 0)]["LapTime"]
    if lap_times.empty:
        return None
    return float(lap_times.median())


def build_lap_windows(session):
    if session.laps.empty:
        return {}, 0

    df = session.laps.copy()
    df["StartTime"] = parse_dates(df["DateStart"])
    df = df.dropna(subset=["LapNumber"])
    if df.empty:
        return {}, 0

    df["LapNumber"] = df["LapNumber"].astype(int)
    total_laps = int(df["LapNumber"].max())

    start_times = {}
    for lap_num, group in df.groupby("LapNumber"):
        valid_starts = group["StartTime"].dropna()
        if not valid_starts.empty:
            start_times[int(lap_num)] = valid_starts.min()

    # Estimate lap 1 start from lap 2 if the API omits it
    if 1 not in start_times and 2 in start_times:
        first_lap_time = get_median_lap_time(df, 1) or 100.0
        start_times[1] = start_times[2] - pd.Timedelta(seconds=first_lap_time)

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
            duration = 95.0 if median_time is None else median_time + 3.0
            end_time = start_time + pd.Timedelta(seconds=duration)

        windows[lap_num] = (start_time, min(end_time, latest_end))

    return windows, total_laps


def build_driver_roster(session):
    codes = get_classified_drivers(session)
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
        total_seconds, tenths = divmod(total_tenths, 10)
        minutes, secs = divmod(total_seconds, 60)
        return f"{minutes:02d}:{secs:02d}.{tenths}"

    total_seconds = max(0, round(seconds))
    minutes, secs = divmod(total_seconds, 60)
    return f"{minutes:02d}:{secs:02d}"


def get_track_outline(session, locations, start_lap, end_lap, fallback_window):
    points = None

    laps = session.laps.copy()
    laps["StartTime"] = parse_dates(laps["DateStart"])
    laps = laps[
        (laps["LapNumber"] >= start_lap)
        & (laps["LapNumber"] <= end_lap)
        & (laps["LapTime"] > 0)
        & (laps["StartTime"].notna())
    ]

    laps_without_pit = laps[laps["IsPitOutLap"] != True]
    if not laps_without_pit.empty:
        laps = laps_without_pit

    for _, lap in laps.sort_values("LapTime").iterrows():
        lap_time = float(lap["LapTime"])
        lap_end = lap["StartTime"] + pd.Timedelta(seconds=lap_time)
        candidate = locations[
            (locations["Driver"] == lap["Driver"])
            & (locations["Date"] >= lap["StartTime"])
            & (locations["Date"] <= lap_end)
        ].sort_values("Date")

        if len(candidate) < 40:
            continue

        recorded_time = (candidate["Date"].iloc[-1] - candidate["Date"].iloc[0]).total_seconds()
        if recorded_time >= lap_time * 0.85:
            points = candidate
            break

    if points is None:
        in_window = locations[
            (locations["Date"] >= fallback_window[0]) & (locations["Date"] <= fallback_window[1])
        ]
        for _, group in in_window.groupby("Driver"):
            if points is None or len(group) > len(points):
                points = group
        if points is not None:
            points = points.sort_values("Date")

    if points is None or len(points) < 20:
        raise ValueError("Not enough track coordinates to draw the circuit layout.")

    step = max(1, len(points) // 250)
    track_x = points["X"].to_numpy(dtype=float)[::step].tolist()
    track_y = points["Y"].to_numpy(dtype=float)[::step].tolist()

    # Close the circuit loop if the last point is near the start line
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


# Drop short bursts of identical GPS coordinates caused by signal glitches
def clean_frozen_gps(driver_df, is_still_racing):
    if len(driver_df) < 6:
        return driver_df

    xs = driver_df["X"].to_numpy(dtype=float)
    ys = driver_df["Y"].to_numpy(dtype=float)
    dates = driver_df["Date"].tolist()
    keep = [True] * len(driver_df)

    i = 1
    while i < len(xs):
        if xs[i] != xs[i - 1] or ys[i] != ys[i - 1]:
            i += 1
            continue

        run_start = i - 1
        while i < len(xs) and xs[i] == xs[run_start] and ys[i] == ys[run_start]:
            i += 1

        run_length = i - run_start
        stopped_seconds = (dates[i - 1] - dates[run_start]).total_seconds()
        is_at_end = i == len(xs)
        is_real_stop = is_still_racing if is_at_end else stopped_seconds >= 10.0

        if run_start > 5 and run_length >= 4 and not is_real_stop:
            for idx in range(run_start + 1, i):
                keep[idx] = False

    return driver_df[keep]


def build_cars(roster, locations, time_grid, race_start, start_lap, still_racing):
    cars = []
    for driver in roster:
        driver_df = locations[locations["Driver"] == driver["code"]].sort_values("Date")
        if driver_df.empty:
            continue

        x_distance = driver_df["X"].max() - driver_df["X"].min()
        y_distance = driver_df["Y"].max() - driver_df["Y"].min()
        if x_distance < 50.0 and y_distance < 50.0:
            continue

        driver_df = clean_frozen_gps(driver_df, driver["code"] in still_racing)
        recorded_times = (driver_df["Date"] - race_start).dt.total_seconds().to_numpy(dtype=float)
        x_values = np.interp(time_grid, recorded_times, driver_df["X"].to_numpy(dtype=float))
        y_values = np.interp(time_grid, recorded_times, driver_df["Y"].to_numpy(dtype=float))

        visible_from = -1.0 if (start_lap == 1 and recorded_times[0] < 15.0) else recorded_times[0] - 2.0
        visible_until = recorded_times[-1] + 5.0

        cars.append(
            {
                "driver": driver,
                "x": [round(float(x), 1) for x in x_values],
                "y": [round(float(y), 1) for y in y_values],
                "visible": [bool(visible_from <= seconds <= visible_until) for seconds in time_grid],
            }
        )
    return cars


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


# Keep only timestamps inside actual lap windows so red-flag gaps are skipped
def get_recorded_times(lap_times, time_step):
    times = np.arange(0.0, lap_times[-1][1] + 0.01, time_step)
    kept = []
    for t in times:
        for lap_start, lap_end in lap_times:
            if lap_start <= t <= lap_end + 0.01:
                kept.append(t)
                break
    return np.array(kept, dtype=float)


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

    if speed_multiplier >= 8:
        time_step = 2.0
    elif speed_multiplier >= 4 or total_seconds > 520.0:
        time_step = 1.0
    else:
        time_step = 0.5

    time_grid = get_recorded_times(lap_times, time_step)
    if len(time_grid) > MAX_FRAMES:
        time_step = round(total_seconds / REDUCED_FRAMES, 1)
        time_grid = get_recorded_times(lap_times, time_step)
    return time_grid, time_step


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


def build_frame_series(
    cars, time_grid, race_start, windows, start_lap, end_lap, total_laps, time_step, top3_by_frame, track
):
    code_to_car = {car["driver"]["code"]: car for car in cars}
    frames_x = []
    frames_y = []
    frames_visible = []
    frame_active_counts = []
    frame_laps = []
    frame_labels = []
    leader_x = []
    leader_y = []

    for frame, seconds in enumerate(time_grid):
        sec_val = float(seconds)
        current_time = race_start + pd.Timedelta(seconds=sec_val)
        current_lap = find_current_lap(current_time, windows, start_lap, end_lap)

        visible = [car["visible"][frame] for car in cars]
        active_count = sum(visible)
        leader_code = top3_by_frame[frame][0]
        leader_car = code_to_car.get(leader_code)
        if leader_car is not None:
            lx, ly = leader_car["x"][frame], leader_car["y"][frame]
        else:
            lx, ly = track["start_x"], track["start_y"]

        clock = format_race_clock(sec_val, show_tenths=time_step < 1.0)
        frames_x.append([car["x"][frame] for car in cars])
        frames_y.append([car["y"][frame] for car in cars])
        frames_visible.append(visible)
        frame_active_counts.append(active_count)
        frame_laps.append(current_lap)
        leader_x.append(lx)
        leader_y.append(ly)
        frame_labels.append(
            f"Lap {current_lap} / {total_laps} · {clock} · P1: {leader_code} · Active: {active_count}"
        )

    return {
        "frame_labels": frame_labels,
        "frame_laps": frame_laps,
        "leader_codes": [top3[0] for top3 in top3_by_frame],
        "p2_codes": [top3[1] for top3 in top3_by_frame],
        "p3_codes": [top3[2] for top3 in top3_by_frame],
        "leader_x": leader_x,
        "leader_y": leader_y,
        "frames_x": frames_x,
        "frames_y": frames_y,
        "frames_visible": frames_visible,
        "frame_active_counts": frame_active_counts,
    }


def get_race_map_data(session, start_lap, end_lap, speed_multiplier=4):
    metadata = get_race_map_metadata(session)
    total_laps = metadata["total_laps"]
    windows = metadata["lap_windows"]
    if not windows:
        raise ValueError("No lap timing data is available for this session.")

    start_lap = int(start_lap)
    end_lap = int(end_lap)
    if start_lap < 1 or end_lap > total_laps or start_lap > end_lap:
        raise ValueError(f"Please choose a valid lap range between 1 and {total_laps}.")
    if end_lap - start_lap + 1 > RACE_MAP_MAX_LAP_RANGE:
        raise ValueError(
            f"Please select at most {RACE_MAP_MAX_LAP_RANGE} laps at a time so playback stays smooth."
        )
    for lap_num in (start_lap, end_lap):
        if lap_num not in windows:
            raise ValueError(f"Lap {lap_num} has no timing data. Please choose a different lap.")

    locations = load_locations(session, windows, start_lap, end_lap)
    track = get_track_outline(session, locations, start_lap, end_lap, windows[start_lap])

    race_start = windows[start_lap][0]
    time_grid, time_step = build_time_grid(windows, start_lap, end_lap, speed_multiplier)

    still_racing = set(session.laps[session.laps["LapNumber"] > end_lap]["Driver"])
    cars = build_cars(
        metadata["drivers"], locations, time_grid, race_start, start_lap, still_racing
    )
    if not cars:
        raise ValueError("No active car movement data is available for the selected laps.")

    fallback_top3 = [car["driver"]["code"] for car in cars[:3]]
    while len(fallback_top3) < 3:
        fallback_top3.append("-")
    top3_by_frame = get_top3_by_frame(session, time_grid, race_start, fallback_top3)

    frame_data = build_frame_series(
        cars, time_grid, race_start, windows, start_lap, end_lap, total_laps, time_step, top3_by_frame, track
    )
    return {
        "start_lap": start_lap,
        "end_lap": end_lap,
        "total_laps": total_laps,
        "dt_step": time_step,
        "drivers": [car["driver"] for car in cars],
        "track": track,
        "bounds": calculate_bounds(track, cars),
        **frame_data,
    }
