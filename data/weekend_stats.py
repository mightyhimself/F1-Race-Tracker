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


def format_delta(seconds, missing="DNF"):
    if seconds is None or pd.isna(seconds):
        return missing
    val = float(seconds)
    if val <= 0.0005:
        return "0.000s"
    return f"+{val:.3f}s"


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
    if col not in weather.columns:
        return None
    vals = pd.to_numeric(weather[col], errors="coerce").dropna()
    if vals.empty:
        return None
    if agg == "min":
        return round(float(vals.min()), 1)
    if agg == "max":
        return round(float(vals.max()), 1)
    return round(float(vals.mean()), 1)


def get_theoretical_best_laps(session):
    laps = session.laps
    has_laps = laps is not None and not laps.empty and "Driver" in laps.columns

    grouped = {}
    if has_laps:
        df = laps.copy()
        df["Driver"] = df["Driver"].astype(str).str.strip().str.upper()
        for col in ("LapTime", "Sector1Time", "Sector2Time", "Sector3Time"):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
                df[col] = df[col].where(df[col] > 0)
            else:
                df[col] = pd.NA
        for drv, grp in df.groupby("Driver", dropna=True):
            grouped[drv] = grp

    all_drivers = set()
    for code in session.driver_num_to_code.values():
        if code:
            all_drivers.add(str(code).strip().upper())
    for code in grouped.keys():
        all_drivers.add(code)
    all_drivers = sorted(all_drivers)

    if not all_drivers:
        return {"rows": [], "summary": {}}

    rows = []
    for code in all_drivers:
        grp = grouped.get(code)
        if grp is not None:
            best_s1 = grp["Sector1Time"].min()
            best_s2 = grp["Sector2Time"].min()
            best_s3 = grp["Sector3Time"].min()
            actual_best = grp["LapTime"].min()
        else:
            best_s1 = best_s2 = best_s3 = actual_best = None

        s1_val = float(best_s1) if pd.notna(best_s1) else None
        s2_val = float(best_s2) if pd.notna(best_s2) else None
        s3_val = float(best_s3) if pd.notna(best_s3) else None

        # Drivers with at least one DNF sector have no values on Actual, Theoretical, or Gap
        if s1_val is not None and s2_val is not None and s3_val is not None:
            theoretical_val = s1_val + s2_val + s3_val
            actual_val = float(actual_best) if pd.notna(actual_best) else None
            delta = max(0.0, actual_val - theoretical_val) if actual_val is not None else None
        else:
            theoretical_val = None
            actual_val = None
            delta = None

        team_name = session.driver_teams.get(code, "")
        if not team_name and grp is not None and "Team" in grp.columns:
            valid_teams = grp["Team"].dropna()
            if not valid_teams.empty:
                team_name = str(valid_teams.iloc[0])

        completed_sectors = 0
        for val in (s1_val, s2_val, s3_val):
            if val is not None:
                completed_sectors += 1

        rows.append(
            {
                "driver": code,
                "team_name": team_name,
                "team_color": get_driver_color(code, session),
                "actual_best": actual_val,
                "actual_best_str": format_lap_time(actual_val, missing="DNF"),
                "best_s1": s1_val,
                "best_s2": s2_val,
                "best_s3": s3_val,
                "best_s1_str": format_lap_time(s1_val, missing="DNF"),
                "best_s2_str": format_lap_time(s2_val, missing="DNF"),
                "best_s3_str": format_lap_time(s3_val, missing="DNF"),
                "theoretical_best": theoretical_val,
                "theoretical_best_str": format_lap_time(theoretical_val, missing="DNF"),
                "delta": delta,
                "delta_str": format_delta(delta, missing="DNF"),
                "completed_sectors": completed_sectors,
                "is_best_actual": False,
                "is_best_s1": False,
                "is_best_s2": False,
                "is_best_s3": False,
                "is_best_theoretical": False,
            }
        )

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
        "fastest_actual_str": format_lap_time(best_actual, missing="-"),
        "fastest_actual_driver": best_actual_driver,
        "fastest_theoretical_str": format_lap_time(best_theo, missing="-"),
        "fastest_theoretical_driver": best_theo_driver,
    }
    return {"rows": rows, "summary": summary}


def get_top_speeds(session):
    laps = session.laps
    if laps is None or laps.empty or "SpeedST" not in laps.columns:
        return pd.DataFrame()

    df = laps.copy()
    df["SpeedST"] = pd.to_numeric(df["SpeedST"], errors="coerce")
    df = df.dropna(subset=["Driver", "SpeedST"])
    df = df[df["SpeedST"] > 0]
    if df.empty:
        return pd.DataFrame()

    # Keep the lap row where each driver reached their top speed
    peak_idx = df.groupby("Driver")["SpeedST"].idxmax()
    peaks = df.loc[peak_idx, ["Driver", "Team", "SpeedST", "LapNumber"]].copy()
    peaks["Color"] = [get_driver_color(c, session) for c in peaks["Driver"]]
    peaks = peaks.sort_values(by=["SpeedST", "Driver"], ascending=[False, True]).reset_index(drop=True)
    return peaks[["Driver", "Team", "Color", "SpeedST", "LapNumber"]]


def get_weather_summary(session):
    weather = session.weather_data
    if weather is None or weather.empty:
        return {}

    rain_periods = 0
    if "Rainfall" in weather.columns:
        raining = pd.to_numeric(weather["Rainfall"], errors="coerce").fillna(0) > 0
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
