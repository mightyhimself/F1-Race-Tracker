import json
import os
import threading
import time
from dataclasses import dataclass

import pandas as pd
import requests

from config import (
    MAX_SEASON,
    MIN_SEASON,
    OPENF1_BASE_URL,
    OPENF1_CACHE_DIR,
    SESSION_CACHE_MAX_SIZE,
    SESSION_CODE_TO_NAME,
    SESSION_NAME_TO_CODE,
)

REQUEST_DELAY = 0.35
REQUEST_TIMEOUT = 25
RETRY_DELAY = 1.0
MAX_ATTEMPTS = 3

_session_cache = {}
_fetch_lock = threading.Lock()
_last_request_time = 0.0


@dataclass
class SessionData:
    session_key: int
    year: int
    gp_name: str
    session_code: str
    session_name: str
    country: str
    location: str
    date_start: str
    driver_colors: dict
    driver_teams: dict
    driver_num_to_code: dict
    laps: pd.DataFrame
    weather_data: pd.DataFrame
    session_results: list = None
    positions: pd.DataFrame = None


def init_cache():
    os.makedirs(OPENF1_CACHE_DIR, exist_ok=True)


def parse_utc_timestamp(value):
    if value is None or pd.isna(value):
        return None
    timestamp = pd.to_datetime(value, errors="coerce", utc=True, format="ISO8601")
    return None if pd.isna(timestamp) else timestamp


def _has_started(start_time):
    return start_time is None or start_time <= pd.Timestamp.now(tz="UTC")


def _read_cache(cache_path):
    if not os.path.exists(cache_path):
        return None
    try:
        with open(cache_path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def _save_cache(cache_path, data):
    with open(cache_path, "w", encoding="utf-8") as file:
        json.dump(data, file)


def _wait_before_request():
    global _last_request_time
    elapsed = time.time() - _last_request_time
    if _last_request_time > 0 and elapsed < REQUEST_DELAY:
        time.sleep(REQUEST_DELAY - elapsed)
    _last_request_time = time.time()


def _send_request(url, params):
    if isinstance(params, str):
        return requests.get(f"{url}?{params}", timeout=REQUEST_TIMEOUT)
    return requests.get(url, params=params, timeout=REQUEST_TIMEOUT)


def _read_response(response):
    if response.status_code == 404:
        return []

    if not response.ok:
        raise RuntimeError(f"Timing data request failed (HTTP {response.status_code}).")

    try:
        data = response.json()
    except ValueError:
        raise RuntimeError("Invalid JSON received from timing data service.")

    if not isinstance(data, list):
        raise RuntimeError(f"Timing data service error: {data}")

    return data


def _fetch_openf1(endpoint, params, cache_filename):
    init_cache()
    cache_path = os.path.join(OPENF1_CACHE_DIR, cache_filename)
    url = f"{OPENF1_BASE_URL}/{endpoint}"
    last_error = None

    with _fetch_lock:
        cached_data = _read_cache(cache_path)
        if cached_data is not None:
            return cached_data

        for _ in range(MAX_ATTEMPTS):
            _wait_before_request()

            try:
                response = _send_request(url, params)
            except requests.RequestException as error:
                last_error = error
                time.sleep(RETRY_DELAY)
                continue

            if response.status_code == 429 or response.status_code >= 500:
                last_error = f"HTTP {response.status_code}"
                time.sleep(RETRY_DELAY)
                continue

            data = _read_response(response)
            if data:
                _save_cache(cache_path, data)
            return data

        raise RuntimeError(f"Could not reach timing data service: {last_error}")


def _fetch_meetings(year):
    year = int(year)
    return _fetch_openf1("meetings", {"year": year}, f"meetings_{year}.json")


def _fetch_sessions(year):
    year = int(year)
    return _fetch_openf1("sessions", {"year": year}, f"sessions_{year}.json")


def get_available_seasons():
    return list(range(MAX_SEASON, MIN_SEASON - 1, -1))


def get_events_for_year(year):
    meetings = _fetch_meetings(year)
    meetings.sort(key=lambda meeting: meeting.get("date_start") or "")
    events = []
    round_num = 0

    for meeting in meetings:
        name = str(meeting.get("meeting_name", "")).strip()
        if not name or "testing" in name.lower():
            continue

        round_num += 1
        start_time = parse_utc_timestamp(meeting.get("date_start"))
        if not _has_started(start_time):
            continue

        events.append(
            {
                "round": round_num,
                "name": name,
                "country": str(meeting.get("country_name", "")),
                "location": str(meeting.get("location", "")),
                "date": start_time.strftime("%Y-%m-%d") if start_time is not None else "",
                "meeting_key": meeting.get("meeting_key"),
            }
        )

    return events


def _find_meeting(year, gp_name):
    target = str(gp_name).strip()
    for meeting in _fetch_meetings(year):
        if str(meeting.get("meeting_name", "")).strip() == target:
            return meeting
    return None


def get_sessions_for_event(year, gp_name):
    meeting = _find_meeting(year, gp_name)
    if meeting is None:
        return None

    meeting_key = meeting.get("meeting_key")
    event_sessions = [
        session for session in _fetch_sessions(year) if session.get("meeting_key") == meeting_key
    ]
    event_sessions.sort(key=lambda session: session.get("date_start") or "")

    sessions = []
    for session in event_sessions:
        session_name = str(session.get("session_name", "")).strip()
        if not session_name:
            continue

        start_time = parse_utc_timestamp(session.get("date_start"))
        if not _has_started(start_time):
            continue

        sessions.append(
            {
                "code": SESSION_NAME_TO_CODE.get(session_name, session_name),
                "name": session_name,
                "session_key": session.get("session_key"),
            }
        )

    return sessions


def find_session_info(year, gp_name, session_code):
    meeting = _find_meeting(year, gp_name)
    if meeting is None:
        raise ValueError(f"Grand Prix '{gp_name}' was not found in the {year} season.")

    for session in _fetch_sessions(year):
        if session.get("meeting_key") != meeting.get("meeting_key"):
            continue
        session_name = str(session.get("session_name", "")).strip()
        if SESSION_NAME_TO_CODE.get(session_name, session_name).upper() == session_code:
            return meeting, session

    raise ValueError(f"Session '{session_code}' was not found for {gp_name} ({year}).")


def _parse_dates(dates):
    return pd.to_datetime(dates, errors="coerce", utc=True, format="ISO8601")


def _normalize_color(raw_hex):
    if not raw_hex:
        return "#FFFFFF"
    cleaned = str(raw_hex).strip().lstrip("#")
    return f"#{cleaned.upper()}" if len(cleaned) == 6 else "#FFFFFF"


def _add_driver_columns(df, num_to_code, teams):
    df["DriverNumber"] = pd.to_numeric(df["driver_number"], errors="coerce")
    df = df.dropna(subset=["DriverNumber"]).copy()
    df["DriverNumber"] = df["DriverNumber"].astype(int)
    df["Driver"] = df["DriverNumber"].map(num_to_code).fillna(df["DriverNumber"].astype(str))
    df["Team"] = df["Driver"].map(teams).fillna("")
    return df


def _build_drivers_info(raw_drivers):
    if not raw_drivers:
        return {}, {}, {}

    colors = {}
    teams = {}
    num_to_code = {}

    for driver in raw_drivers:
        num = driver.get("driver_number")
        code = driver.get("name_acronym")
        if num is None or not code:
            continue
        code_str = str(code).strip().upper()
        num_to_code[int(num)] = code_str
        teams[code_str] = str(driver.get("team_name") or "").strip()
        colors[code_str] = _normalize_color(driver.get("team_colour"))

    return colors, teams, num_to_code


def _build_laps_df(raw_laps, num_to_code, teams):
    if not raw_laps:
        return pd.DataFrame()

    df = pd.DataFrame(raw_laps)
    if "driver_number" not in df.columns:
        return pd.DataFrame()

    df = _add_driver_columns(df, num_to_code, teams)
    rename_map = {
        "lap_number": "LapNumber",
        "lap_duration": "LapTime",
        "duration_sector_1": "Sector1Time",
        "duration_sector_2": "Sector2Time",
        "duration_sector_3": "Sector3Time",
        "st_speed": "SpeedST",
        "i1_speed": "SpeedI1",
        "i2_speed": "SpeedI2",
        "is_pit_out_lap": "IsPitOutLap",
        "date_start": "DateStart",
    }
    for old_name, new_name in rename_map.items():
        df[new_name] = df[old_name] if old_name in df.columns else pd.NA

    numeric_cols = [
        "LapNumber", "LapTime", "Sector1Time", "Sector2Time",
        "Sector3Time", "SpeedST", "SpeedI1", "SpeedI2",
    ]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    keep_cols = ["Driver", "DriverNumber", "Team"] + list(rename_map.values())
    return df[keep_cols].copy()


def _build_weather_df(raw_weather):
    if not raw_weather:
        return pd.DataFrame()

    df = pd.DataFrame(raw_weather)
    if "date" in df.columns:
        df["Date"] = _parse_dates(df["date"])
        df = df.dropna(subset=["Date"]).sort_values("Date").reset_index(drop=True)
        if df.empty:
            return pd.DataFrame()
        start_time = df["Date"].iloc[0]
        df["TimeMin"] = (df["Date"] - start_time).dt.total_seconds() / 60.0
    else:
        df["Date"] = pd.NaT
        df["TimeMin"] = pd.NA

    weather_cols = {
        "track_temperature": "TrackTemp",
        "air_temperature": "AirTemp",
        "humidity": "Humidity",
        "wind_speed": "WindSpeed",
        "rainfall": "Rainfall",
    }
    for old_name, new_name in weather_cols.items():
        if old_name in df.columns:
            df[new_name] = pd.to_numeric(df[old_name], errors="coerce")
        else:
            df[new_name] = pd.NA

    if (df["TrackTemp"].dropna() > 0).any():
        df.loc[df["TrackTemp"] <= 0, "TrackTemp"] = pd.NA

    return df[["Date", "TimeMin", "TrackTemp", "AirTemp", "Humidity", "WindSpeed", "Rainfall"]].copy()


def _build_positions_df(raw_positions, num_to_code, teams):
    df = pd.DataFrame(raw_positions)
    for column in ("driver_number", "position", "date"):
        if column not in df.columns:
            return pd.DataFrame()

    df = _add_driver_columns(df, num_to_code, teams)
    df["Position"] = pd.to_numeric(df["position"], errors="coerce")
    df["Date"] = _parse_dates(df["date"])

    df = df.dropna(subset=["Position", "Date"]).copy()
    df["Position"] = df["Position"].astype(int)

    keep_cols = ["Date", "Driver", "DriverNumber", "Team", "Position"]
    return df[keep_cols].sort_values("Date").reset_index(drop=True)


def _remember_session(cache_key, session_data):
    if len(_session_cache) >= SESSION_CACHE_MAX_SIZE:
        oldest_key = list(_session_cache.keys())[0]
        del _session_cache[oldest_key]
    _session_cache[cache_key] = session_data


def load_session(year, gp, session_type):
    year = int(year)
    gp_name = str(gp).strip()
    session_type = str(session_type).strip()
    session_code = SESSION_NAME_TO_CODE.get(session_type, session_type.upper())
    cache_key = (year, gp_name, session_code)

    if cache_key in _session_cache:
        session_data = _session_cache.pop(cache_key)
        _session_cache[cache_key] = session_data
        return session_data

    meeting, session_meta = find_session_info(year, gp_name, session_code)
    session_key = int(session_meta["session_key"])
    session_name = str(session_meta.get("session_name") or SESSION_CODE_TO_NAME.get(session_code, session_code))

    raw_drivers = _fetch_openf1("drivers", {"session_key": session_key}, f"drivers_{session_key}.json")
    raw_laps = _fetch_openf1("laps", {"session_key": session_key}, f"laps_{session_key}.json")
    raw_weather = _fetch_openf1("weather", {"session_key": session_key}, f"weather_{session_key}.json")

    driver_colors, driver_teams, num_to_code = _build_drivers_info(raw_drivers)
    laps_df = _build_laps_df(raw_laps, num_to_code, driver_teams)
    weather_df = _build_weather_df(raw_weather)

    if laps_df.empty and weather_df.empty:
        raise RuntimeError(f"No timing or weather data is available yet for {gp_name} - {session_name} ({year}).")

    session_data = SessionData(
        session_key=session_key,
        year=year,
        gp_name=gp_name,
        session_code=session_code,
        session_name=session_name,
        country=str(meeting.get("country_name", "")),
        location=str(meeting.get("location", "")),
        date_start=str(session_meta.get("date_start", "")),
        driver_colors=driver_colors,
        driver_teams=driver_teams,
        driver_num_to_code=num_to_code,
        laps=laps_df,
        weather_data=weather_df,
    )

    _remember_session(cache_key, session_data)
    return session_data


def load_session_positions(session):
    if session.positions is None:
        raw_positions = _fetch_openf1(
            "position",
            {"session_key": session.session_key},
            f"position_{session.session_key}.json",
        )
        session.positions = _build_positions_df(
            raw_positions, session.driver_num_to_code, session.driver_teams
        )
    return session.positions


def load_session_results(session):
    if session.session_results is not None:
        return session.session_results

    try:
        raw_results = _fetch_openf1(
            "session_result",
            {"session_key": session.session_key},
            f"session_result_{session.session_key}.json",
        )
    except RuntimeError:
        session.session_results = []
        return session.session_results

    results = []
    for item in raw_results:
        driver_number = item.get("driver_number")
        position = item.get("position")
        if driver_number is None or position is None:
            continue

        driver_code = session.driver_num_to_code.get(int(driver_number), str(driver_number))
        results.append({"driver": driver_code, "position": int(position)})

    results.sort(key=lambda result: (result["position"], result["driver"]))
    session.session_results = results
    return session.session_results


def _format_utc_iso(timestamp):
    return timestamp.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def build_time_query(session_key, start_dt, end_dt, pad_seconds, driver_number=None):
    fetch_start = start_dt - pd.Timedelta(seconds=pad_seconds)
    fetch_end = end_dt + pd.Timedelta(seconds=pad_seconds)
    parts = [f"session_key={session_key}"]
    if driver_number is not None:
        parts.append(f"driver_number={driver_number}")
    parts.append(f"date>={_format_utc_iso(fetch_start)}")
    parts.append(f"date<={_format_utc_iso(fetch_end)}")
    return "&".join(parts)


def _clean_xy_rows(df):
    if "date" not in df.columns:
        return pd.DataFrame()

    df["Date"] = _parse_dates(df["date"])
    df["X"] = pd.to_numeric(df["x"], errors="coerce") if "x" in df.columns else pd.NA
    df["Y"] = pd.to_numeric(df["y"], errors="coerce") if "y" in df.columns else pd.NA

    df = df.dropna(subset=["Date", "X", "Y"]).sort_values("Date").reset_index(drop=True)
    valid_points = (df["X"] != 0) | (df["Y"] != 0)
    if valid_points.any():
        df = df[valid_points].reset_index(drop=True)
    return df


def load_lap_car_data(session, driver_number, start_dt, end_dt, lap_num):
    query_str = build_time_query(session.session_key, start_dt, end_dt, 1.5, driver_number)
    cache_name = f"car_data_{session.session_key}_{driver_number}_lap{lap_num}.json"
    raw_rows = _fetch_openf1("car_data", query_str, cache_name)
    if not raw_rows:
        return pd.DataFrame()

    df = pd.DataFrame(raw_rows)
    if "date" not in df.columns:
        return pd.DataFrame()

    df["Date"] = _parse_dates(df["date"])
    car_cols = {
        "speed": "Speed",
        "throttle": "Throttle",
        "brake": "Brake",
        "n_gear": "Gear",
    }
    for old_name, new_name in car_cols.items():
        if old_name in df.columns:
            df[new_name] = pd.to_numeric(df[old_name], errors="coerce")
        else:
            df[new_name] = 0.0

    df = df.dropna(subset=["Date", "Speed"]).sort_values("Date").reset_index(drop=True)
    return df[["Date", "Speed", "Throttle", "Brake", "Gear"]].copy()


def load_lap_location(session, driver_number, start_dt, end_dt, lap_num):
    query_str = build_time_query(session.session_key, start_dt, end_dt, 1.5, driver_number)
    cache_name = f"location_{session.session_key}_{driver_number}_lap{lap_num}.json"
    raw_rows = _fetch_openf1("location", query_str, cache_name)
    if not raw_rows:
        return pd.DataFrame()

    df = _clean_xy_rows(pd.DataFrame(raw_rows))
    if df.empty:
        return pd.DataFrame()
    return df[["Date", "X", "Y"]].copy()


def load_race_lap_location(session, lap_num, start_dt, end_dt):
    query_str = build_time_query(session.session_key, start_dt, end_dt, 1.0)
    cache_name = f"race_loc_{session.session_key}_lap{lap_num}.json"
    raw_rows = _fetch_openf1("location", query_str, cache_name)
    if not raw_rows:
        return pd.DataFrame()

    df = pd.DataFrame(raw_rows)
    if "driver_number" not in df.columns:
        return pd.DataFrame()

    df = _add_driver_columns(df, session.driver_num_to_code, session.driver_teams)
    df = _clean_xy_rows(df)
    if df.empty:
        return pd.DataFrame()
    return df[["Date", "Driver", "DriverNumber", "X", "Y"]].copy()


def get_session_summary(session):
    session_date = parse_utc_timestamp(session.date_start)
    laps = session.laps

    total_laps = 0
    if not laps.empty and "LapNumber" in laps.columns:
        last_lap = laps["LapNumber"].max()
        total_laps = int(last_lap) if pd.notna(last_lap) else 0

    num_drivers = len(session.driver_num_to_code)
    if num_drivers == 0 and not laps.empty and "Driver" in laps.columns:
        num_drivers = int(laps["Driver"].nunique())

    return {
        "event_name": session.gp_name,
        "country": session.country,
        "location": session.location,
        "year": session.year,
        "session_name": session.session_name,
        "date": session_date.strftime("%Y-%m-%d") if session_date is not None else "",
        "num_drivers": num_drivers,
        "total_laps": total_laps,
    }


def fetch_stints(session_key):
    return pd.DataFrame(_fetch_openf1("stints", {"session_key": session_key}, f"stints_{session_key}.json"))


def fetch_positions(session_key):
    return pd.DataFrame(_fetch_openf1("position", {"session_key": session_key}, f"position_{session_key}.json"))


def fetch_race_control(session_key):
    return pd.DataFrame(_fetch_openf1("race_control", {"session_key": session_key}, f"race_control_{session_key}.json"))


def fetch_session_result(session_key):
    return _fetch_openf1("session_result", {"session_key": session_key}, f"session_result_{session_key}.json")
