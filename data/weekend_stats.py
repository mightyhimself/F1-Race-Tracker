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


def format_delta(seconds):
    if seconds is None:
        return "DNF"
    if seconds <= 0.0005:
        return "0.000s"
    return f"+{seconds:.3f}s"


def mark_best(rows, value_key, flag_key):
    values = [r for r in rows if r[value_key] is not None]
    if not values:
        return None, None
    best_val = min(r[value_key] for r in values)
    leader = None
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


def build_driver_row(code, grp, session):
    best_s1 = best_s2 = best_s3 = actual_best = None
    if grp is not None:
        best_s1 = grp["Sector1Time"].min()
        best_s2 = grp["Sector2Time"].min()
        best_s3 = grp["Sector3Time"].min()
        actual_best = grp["LapTime"].min()

    s1 = float(best_s1) if pd.notna(best_s1) else None
    s2 = float(best_s2) if pd.notna(best_s2) else None
    s3 = float(best_s3) if pd.notna(best_s3) else None

    if s1 is not None and s2 is not None and s3 is not None:
        theoretical = s1 + s2 + s3
        actual = float(actual_best) if pd.notna(actual_best) else None
        delta = max(0.0, actual - theoretical) if actual is not None else None
    else:
        theoretical = None
        actual = None
        delta = None

    completed_sectors = 0
    for val in (s1, s2, s3):
        if val is not None:
            completed_sectors += 1

    return {
        "driver": code,
        "team_name": session.driver_teams.get(code, ""),
        "team_color": get_driver_color(code, session),
        "actual_best": actual,
        "actual_best_str": format_lap_time(actual, missing="DNF"),
        "best_s1": s1,
        "best_s2": s2,
        "best_s3": s3,
        "best_s1_str": format_lap_time(s1, missing="DNF"),
        "best_s2_str": format_lap_time(s2, missing="DNF"),
        "best_s3_str": format_lap_time(s3, missing="DNF"),
        "theoretical_best": theoretical,
        "theoretical_best_str": format_lap_time(theoretical, missing="DNF"),
        "delta": delta,
        "delta_str": format_delta(delta),
        "completed_sectors": completed_sectors,
        "is_best_actual": False,
        "is_best_s1": False,
        "is_best_s2": False,
        "is_best_s3": False,
        "is_best_theoretical": False,
    }


def get_theoretical_best_laps(session):
    grouped = {}
    if not session.laps.empty:
        df = session.laps.copy()
        for col in ("LapTime", "Sector1Time", "Sector2Time", "Sector3Time"):
            df[col] = df[col].where(df[col] > 0)
        for drv, grp in df.groupby("Driver"):
            grouped[drv] = grp

    all_drivers = set(session.driver_num_to_code.values())
    for code in grouped:
        all_drivers.add(code)
    all_drivers = sorted(all_drivers)

    if not all_drivers:
        return {"rows": [], "summary": {}}

    rows = []
    for code in all_drivers:
        rows.append(build_driver_row(code, grouped.get(code), session))

    rows.sort(
        key=lambda r: (
            r["actual_best"] if r["actual_best"] is not None else float("inf"),
            r["theoretical_best"] if r["theoretical_best"] is not None else float("inf"),
            -r["completed_sectors"],
            r["driver"],
        )
    )
    for idx, row in enumerate(rows, start=1):
        row["rank"] = idx

    best_actual, best_actual_driver = mark_best(rows, "actual_best", "is_best_actual")
    best_theo, best_theo_driver = mark_best(rows, "theoretical_best", "is_best_theoretical")
    mark_best(rows, "best_s1", "is_best_s1")
    mark_best(rows, "best_s2", "is_best_s2")
    mark_best(rows, "best_s3", "is_best_s3")

    summary = {
        "fastest_actual_str": format_lap_time(best_actual),
        "fastest_actual_driver": best_actual_driver,
        "fastest_theoretical_str": format_lap_time(best_theo),
        "fastest_theoretical_driver": best_theo_driver,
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
    return {"driver": first["Driver"], "speed": int(round(first["SpeedST"]))}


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
