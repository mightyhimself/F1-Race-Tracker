import pandas as pd

from charts.theme import get_driver_color


def format_lap_time(seconds, missing="-"):
    if seconds is None or pd.isna(seconds) or seconds <= 0:
        return missing
    total_ms = int(round(float(seconds) * 1000))
    minutes = total_ms // 60000
    secs = (total_ms % 60000) / 1000.0
    if minutes > 0:
        return f"{minutes}:{secs:06.3f}"
    return f"{secs:.3f}"


def format_delta(seconds, missing="No Time"):
    if seconds is None:
        return missing
    if seconds <= 0.0005:
        return "0.000s"
    return f"+{seconds:.3f}s"


def mark_best(rows, value_key, flag_key):
    values = [r for r in rows if r[value_key] is not None]
    if not values:
        return None, None
    best_val = min(r[value_key] for r in values)
    leader = None

    # Small tolerance so tied fastest times both get highlighted purple
    for r in values:
        if abs(r[value_key] - best_val) < 0.0001:
            r[flag_key] = True
            if leader is None:
                leader = r["driver"]
    return best_val, leader


def weather_stat(weather, col, agg):
    vals = weather[col].dropna()
    if vals.empty:
        return None
    if agg == "min":
        return round(float(vals.min()), 1)
    if agg == "max":
        return round(float(vals.max()), 1)
    return round(float(vals.mean()), 1)


def get_driver_bests(grp):
    if grp is None:
        return None, None, None, None
    s1 = grp["Sector1Time"].min()
    s2 = grp["Sector2Time"].min()
    s3 = grp["Sector3Time"].min()
    actual = grp["LapTime"].min()
    return (
        float(s1) if pd.notna(s1) else None,
        float(s2) if pd.notna(s2) else None,
        float(s3) if pd.notna(s3) else None,
        float(actual) if pd.notna(actual) else None,
    )


def build_driver_row(code, grp, session):
    s1, s2, s3, raw_actual = get_driver_bests(grp)
    if s1 is not None and s2 is not None and s3 is not None:
        ideal = s1 + s2 + s3
        actual = raw_actual
        delta = max(0.0, actual - ideal) if actual is not None else None
    else:
        ideal = None
        actual = None
        delta = None

    completed_sectors = sum(v is not None for v in (s1, s2, s3))
    is_race = session.session_code in {"R", "S"}
    has_timed_lap = raw_actual is not None

    # Race drivers with no completed lap show DNF; missing individual sectors show No Time
    lap_missing = "DNF" if (is_race and not has_timed_lap) else "No Time"
    sector_missing = "DNF" if (is_race and not has_timed_lap and completed_sectors == 0) else "No Time"

    return {
        "driver": code,
        "team_name": session.driver_teams.get(code, ""),
        "team_color": get_driver_color(code, session),
        "actual_best": actual,
        "actual_best_str": format_lap_time(actual, missing=lap_missing),
        "best_s1": s1,
        "best_s2": s2,
        "best_s3": s3,
        "best_s1_str": format_lap_time(s1, missing=sector_missing),
        "best_s2_str": format_lap_time(s2, missing=sector_missing),
        "best_s3_str": format_lap_time(s3, missing=sector_missing),
        "ideal_best": ideal,
        "ideal_best_str": format_lap_time(ideal, missing=lap_missing),
        "delta": delta,
        "delta_str": format_delta(delta, missing=lap_missing),
        "completed_sectors": completed_sectors,
        "is_best_actual": False,
        "is_best_s1": False,
        "is_best_s2": False,
        "is_best_s3": False,
        "is_best_ideal": False,
    }


def group_valid_laps(laps):
    if laps.empty:
        return {}
    df = laps.copy()

    # Treat 0 or negative API values as missing
    for col in ("LapTime", "Sector1Time", "Sector2Time", "Sector3Time"):
        df[col] = df[col].where(df[col] > 0)
    return {drv: grp for drv, grp in df.groupby("Driver")}


def row_sort_key(row):
    actual = row["actual_best"] if row["actual_best"] is not None else 999999
    ideal = row["ideal_best"] if row["ideal_best"] is not None else 999999
    return (actual, ideal, -row["completed_sectors"], row["driver"])


def get_ideal_best_laps(session):
    grouped = group_valid_laps(session.laps)
    all_drivers = sorted(set(session.driver_num_to_code.values()) | set(grouped))
    if not all_drivers:
        return {"rows": [], "summary": {}}

    rows = [build_driver_row(code, grouped.get(code), session) for code in all_drivers]

    rows.sort(key=row_sort_key)
    for idx, row in enumerate(rows, start=1):
        row["rank"] = idx

    best_actual, best_actual_driver = mark_best(rows, "actual_best", "is_best_actual")
    best_ideal, best_ideal_driver = mark_best(rows, "ideal_best", "is_best_ideal")
    mark_best(rows, "best_s1", "is_best_s1")
    mark_best(rows, "best_s2", "is_best_s2")
    mark_best(rows, "best_s3", "is_best_s3")

    summary = {
        "fastest_actual_str": format_lap_time(best_actual),
        "fastest_actual_driver": best_actual_driver,
        "fastest_actual_color": get_driver_color(best_actual_driver, session) if best_actual_driver else None,
        "fastest_ideal_str": format_lap_time(best_ideal),
        "fastest_ideal_driver": best_ideal_driver,
        "fastest_ideal_color": get_driver_color(best_ideal_driver, session) if best_ideal_driver else None,
    }
    return {"rows": rows, "summary": summary}


def get_top_speeds(session):
    if session.laps.empty:
        return pd.DataFrame()

    df = session.laps.dropna(subset=["SpeedST"])
    df = df[df["SpeedST"] > 0]
    if df.empty:
        return pd.DataFrame()

    peak_idx = df.groupby("Driver")["SpeedST"].idxmax()
    peaks = df.loc[peak_idx, ["Driver", "Team", "SpeedST", "LapNumber"]].copy()
    peaks["Color"] = [get_driver_color(c, session) for c in peaks["Driver"]]
    peaks = peaks.sort_values(by=["SpeedST", "Driver"], ascending=[False, True]).reset_index(drop=True)
    return peaks[["Driver", "Team", "Color", "SpeedST", "LapNumber"]]


def get_top_speed_leader(top_speeds):
    if top_speeds.empty:
        return None
    first = top_speeds.iloc[0]
    return {
        "driver": first["Driver"],
        "speed": int(round(first["SpeedST"])),
        "color": first["Color"],
    }


def get_weather_summary(session):
    weather = session.weather_data
    if weather.empty:
        return {}

    rain_periods = 0
    raining = weather["Rainfall"].fillna(0) > 0
    in_rain = False
    for flag in raining:
        if flag and not in_rain:
            rain_periods += 1
            in_rain = True
        elif not flag and in_rain:
            in_rain = False

    return {
        "track_min": weather_stat(weather, "TrackTemp", "min"),
        "track_max": weather_stat(weather, "TrackTemp", "max"),
        "air_min": weather_stat(weather, "AirTemp", "min"),
        "air_max": weather_stat(weather, "AirTemp", "max"),
        "humidity_avg": weather_stat(weather, "Humidity", "mean"),
        "wind_max": weather_stat(weather, "WindSpeed", "max"),
        "had_rain": rain_periods > 0,
        "rain_periods_count": rain_periods,
    }
