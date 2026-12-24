import json
import os
import threading
import time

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

_session_cache = {}
_fetch_lock = threading.Lock() # Lock prevents parallel Dash callbacks from writing the same cache file at once
_last_request_time = 0.0


class SessionData:
    def __init__(self, session_key, year, gp_name, session_code, session_name):
        self.session_key = session_key
        self.year = year
        self.gp_name = gp_name
        self.session_code = session_code
        self.session_name = session_name
        self.country = ""
        self.location = ""
        self.date_start = ""
        self.driver_colors = {}
        self.driver_teams = {}
        self.driver_num_to_code = {}
        self.laps = pd.DataFrame()
        self.weather_data = pd.DataFrame()
        self.session_results = None
        self.positions = None


def init_cache():
    os.makedirs(OPENF1_CACHE_DIR, exist_ok=True)


def parse_dates(dates):
    return pd.to_datetime(dates, errors="coerce", utc=True, format="ISO8601")


def parse_utc_timestamp(value):
    if value is None or pd.isna(value):
        return None
    timestamp = parse_dates(value)
    return None if pd.isna(timestamp) else timestamp


def _request_json(url, params):
    global _last_request_time
    last_error = None

    for _ in range(3):
        # Throttle requests to stay under OpenF1's rate limit
        wait_time = 0.35 - (time.time() - _last_request_time)
        if _last_request_time > 0 and wait_time > 0:
            time.sleep(wait_time)
        _last_request_time = time.time()

        try:
            if isinstance(params, str):
                response = requests.get(f"{url}?{params}", timeout=25)
            else:
                response = requests.get(url, params=params, timeout=25)
        except requests.RequestException as error:
            last_error = error
            time.sleep(1.0)
            continue

        # OpenF1 returns 404 when a session simply has no records for that endpoint
        if response.status_code == 404:
            return []
        if response.status_code == 429 or response.status_code >= 500:
            last_error = f"HTTP {response.status_code}"
            time.sleep(1.0)
            continue
        if not response.ok:
            raise RuntimeError(f"Timing data request failed (HTTP {response.status_code}).")

        try:
            data = response.json()
        except ValueError:
            raise RuntimeError("Invalid JSON received from timing data service.")

        if not isinstance(data, list):
            raise RuntimeError(f"Timing data service error: {data}")
        return data

    raise RuntimeError(f"Could not reach timing data service: {last_error}")


def _fetch_openf1(endpoint, params, cache_filename):
    init_cache()
    cache_path = os.path.join(OPENF1_CACHE_DIR, cache_filename)
    url = f"{OPENF1_BASE_URL}/{endpoint}"

    with _fetch_lock:
        if os.path.exists(cache_path):
            try:
                with open(cache_path, "r", encoding="utf-8") as file:
                    return json.load(file)
            except (OSError, ValueError):
                pass

        data = _request_json(url, params)
        if data:
            with open(cache_path, "w", encoding="utf-8") as file:
                json.dump(data, file)
        return data


def _fetch_for_session(endpoint, session_key):
    return _fetch_openf1(endpoint, {"session_key": session_key}, f"{endpoint}_{session_key}.json")


def get_available_seasons():
    return list(range(MAX_SEASON, MIN_SEASON - 1, -1))


def get_events_for_year(year):
    year = int(year)
    meetings = _fetch_openf1("meetings", {"year": year}, f"meetings_{year}.json")
    meetings.sort(key=lambda meeting: meeting.get("date_start") or "")
    now_utc = pd.Timestamp.now(tz="UTC")
    events = []
    round_num = 0

    for meeting in meetings:
        name = str(meeting.get("meeting_name", "")).strip()

        # Skip pre-season testing and cancelled rounds
        if meeting.get("is_cancelled") or not name or "testing" in name.lower():
            continue

        round_num += 1
        start_time = parse_utc_timestamp(meeting.get("date_start"))

        # Hide future weekends that haven't started yet
        if start_time is not None and start_time > now_utc:
            continue

        events.append({
            "round": round_num,
            "name": name,
            "country": str(meeting.get("country_name", "")),
            "location": str(meeting.get("location", "")),
            "date": start_time.strftime("%Y-%m-%d") if start_time is not None else "",
        })

    return events


def _get_meeting_sessions(year, gp_name):
    year = int(year)
    target = str(gp_name).strip()
    meetings = _fetch_openf1("meetings", {"year": year}, f"meetings_{year}.json")

    meeting = None
    for item in meetings:
        if not item.get("is_cancelled") and str(item.get("meeting_name", "")).strip() == target:
            meeting = item
            break

    if meeting is None:
        return None, []

    all_sessions = _fetch_openf1("sessions", {"year": year}, f"sessions_{year}.json")
    matching = [s for s in all_sessions if s.get("meeting_key") == meeting.get("meeting_key")]
    matching.sort(key=lambda s: s.get("date_start") or "")
    return meeting, matching


def get_sessions_for_event(year, gp_name):
    meeting, event_sessions = _get_meeting_sessions(year, gp_name)
    if meeting is None:
        return None

    now_utc = pd.Timestamp.now(tz="UTC")
    sessions = []
    for s in event_sessions:
        name = str(s.get("session_name", "")).strip()
        start_time = parse_utc_timestamp(s.get("date_start"))
        if not name or (start_time is not None and start_time > now_utc):
            continue

        sessions.append({
            "code": SESSION_NAME_TO_CODE.get(name, name),
            "name": name,
        })

    return sessions


def _find_session(year, gp_name, session_code):
    meeting, event_sessions = _get_meeting_sessions(year, gp_name)
    if meeting is None:
        raise ValueError(f"Grand Prix '{gp_name}' was not found in the {year} season.")

    for s in event_sessions:
        name = str(s.get("session_name", "")).strip()
        if SESSION_NAME_TO_CODE.get(name, name).upper() == session_code:
            return meeting, s

    raise ValueError(f"Session '{session_code}' was not found for {gp_name} ({year}).")


def add_driver_columns(df, num_to_code, teams):
    df["DriverNumber"] = pd.to_numeric(df["driver_number"], errors="coerce")
    df = df.dropna(subset=["DriverNumber"]).copy()
    df["DriverNumber"] = df["DriverNumber"].astype(int)
    df["Driver"] = df["DriverNumber"].map(num_to_code).fillna(df["DriverNumber"].astype(str))
    df["Team"] = df["Driver"].map(teams).fillna("")
    return df


def _build_drivers_info(raw_drivers):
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

        raw_hex = str(driver.get("team_colour") or "").strip().lstrip("#")
        colors[code_str] = f"#{raw_hex.upper()}" if len(raw_hex) == 6 else "#FFFFFF"

    return colors, teams, num_to_code


def _build_laps_df(raw_laps, num_to_code, teams):
    if not raw_laps:
        return pd.DataFrame()

    df = pd.DataFrame(raw_laps)
    if "driver_number" not in df.columns:
        return pd.DataFrame()

    df = add_driver_columns(df, num_to_code, teams)
    rename_map = {
        "lap_number": "LapNumber",
        "lap_duration": "LapTime",
        "duration_sector_1": "Sector1Time",
        "duration_sector_2": "Sector2Time",
        "duration_sector_3": "Sector3Time",
        "st_speed": "SpeedST",
        "is_pit_out_lap": "IsPitOutLap",
        "date_start": "DateStart",
    }
    cols = ["Driver", "DriverNumber", "Team"] + list(rename_map.values())
    df = df.rename(columns=rename_map).reindex(columns=cols)

    for col in ("LapNumber", "LapTime", "Sector1Time", "Sector2Time", "Sector3Time", "SpeedST"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def _build_weather_df(raw_weather):
    if not raw_weather:
        return pd.DataFrame()

    df = pd.DataFrame(raw_weather)
    if "date" in df.columns:
        df["Date"] = parse_dates(df["date"])
        df = df.dropna(subset=["Date"]).sort_values("Date")

    rename_map = {
        "track_temperature": "TrackTemp",
        "air_temperature": "AirTemp",
        "humidity": "Humidity",
        "wind_speed": "WindSpeed",
        "rainfall": "Rainfall",
    }
    cols = list(rename_map.values())
    df = df.rename(columns=rename_map).reindex(columns=cols)
    for col in cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Drop 0°C sensor glitches when valid track temperatures exist
    if (df["TrackTemp"].dropna() > 0).any():
        df.loc[df["TrackTemp"] <= 0, "TrackTemp"] = pd.NA
    return df.reset_index(drop=True)


def load_session(year, gp, session_type):
    year = int(year)
    gp_name = str(gp).strip()
    session_text = str(session_type).strip()
    session_code = SESSION_NAME_TO_CODE.get(session_text, session_text.upper())
    cache_key = (year, gp_name, session_code)

    if cache_key in _session_cache:
        return _session_cache[cache_key]

    meeting, meta = _find_session(year, gp_name, session_code)
    session_key = int(meta["session_key"])
    default_name = SESSION_CODE_TO_NAME.get(session_code, session_code)
    session_name = str(meta.get("session_name") or default_name)

    colors, teams, num_to_code = _build_drivers_info(_fetch_for_session("drivers", session_key))
    laps_df = _build_laps_df(_fetch_for_session("laps", session_key), num_to_code, teams)
    weather_df = _build_weather_df(_fetch_for_session("weather", session_key))

    if laps_df.empty and weather_df.empty:
        raise RuntimeError(f"No timing or weather data is available yet for {gp_name} - {session_name} ({year}).")

    session = SessionData(session_key, year, gp_name, session_code, session_name)
    session.country = str(meeting.get("country_name", ""))
    session.location = str(meeting.get("location", ""))
    session.date_start = str(meta.get("date_start", ""))
    session.driver_colors = colors
    session.driver_teams = teams
    session.driver_num_to_code = num_to_code
    session.laps = laps_df
    session.weather_data = weather_df

    # Keep only the 3 most recent sessions in memory
    if len(_session_cache) >= SESSION_CACHE_MAX_SIZE:
        oldest_key = list(_session_cache.keys())[0]
        del _session_cache[oldest_key]
    _session_cache[cache_key] = session

    return session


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


def load_session_positions(session):
    if session.positions is not None:
        return session.positions

    df = pd.DataFrame(_fetch_for_session("position", session.session_key))
    for col in ("driver_number", "position", "date"):
        if col not in df.columns:
            session.positions = pd.DataFrame()
            return session.positions

    df = add_driver_columns(df, session.driver_num_to_code, session.driver_teams)
    df["Position"] = pd.to_numeric(df["position"], errors="coerce")
    df["Date"] = parse_dates(df["date"])
    df = df.dropna(subset=["Position", "Date"]).copy()
    df["Position"] = df["Position"].astype(int)

    cols = ["Date", "Driver", "DriverNumber", "Team", "Position"]
    session.positions = df[cols].sort_values("Date").reset_index(drop=True)
    return session.positions


def load_session_results(session):
    if session.session_results is not None:
        return session.session_results

    try:
        raw = _fetch_for_session("session_result", session.session_key)
    except RuntimeError:
        return []

    results = []
    for item in raw:
        num = item.get("driver_number")
        if num is None:
            continue

        try:
            pos = int(item.get("position"))
        except (TypeError, ValueError):
            pos = None

        results.append({
            "driver": session.driver_num_to_code.get(int(num), str(num)),
            "position": pos,
            "duration": item.get("duration"),
        })

    results.sort(key=lambda result: result["position"] or 999)
    session.session_results = results
    return results


def get_classified_drivers(session):
    results = load_session_results(session)
    return [result["driver"] for result in results if result["position"] is not None]


def fetch_stints(session_key):
    return pd.DataFrame(_fetch_for_session("stints", session_key))


def fetch_race_control(session_key):
    return pd.DataFrame(_fetch_for_session("race_control", session_key))


def _build_time_query(session_key, start_dt, end_dt, pad_seconds, driver_number=None):
    fetch_start = start_dt - pd.Timedelta(seconds=pad_seconds)
    fetch_end = end_dt + pd.Timedelta(seconds=pad_seconds)
    parts = [f"session_key={session_key}"]
    if driver_number is not None:
        parts.append(f"driver_number={driver_number}")
    parts.append(f"date>={fetch_start.strftime('%Y-%m-%dT%H:%M:%S.%fZ')}")
    parts.append(f"date<={fetch_end.strftime('%Y-%m-%dT%H:%M:%S.%fZ')}")
    return "&".join(parts)


def _fetch_locations(session_key, start_dt, end_dt, pad_seconds, cache_name, driver_number=None):
    query = _build_time_query(session_key, start_dt, end_dt, pad_seconds, driver_number)
    raw = _fetch_openf1("location", query, cache_name)
    if not raw:
        return pd.DataFrame()

    df = pd.DataFrame(raw)
    if "date" not in df.columns or "x" not in df.columns or "y" not in df.columns:
        return pd.DataFrame()

    df["Date"] = parse_dates(df["date"])
    df["X"] = pd.to_numeric(df["x"], errors="coerce")
    df["Y"] = pd.to_numeric(df["y"], errors="coerce")
    df = df.dropna(subset=["Date", "X", "Y"]).sort_values("Date")

    # Filter out (0, 0) GPS dropouts when real track coordinates exist
    non_zero = df[(df["X"] != 0) | (df["Y"] != 0)]
    if not non_zero.empty:
        df = non_zero
    return df.reset_index(drop=True)


def load_lap_car_data(session, driver_number, start_dt, end_dt, lap_num):
    query = _build_time_query(session.session_key, start_dt, end_dt, 1.5, driver_number)
    cache_name = f"car_data_{session.session_key}_{driver_number}_lap{lap_num}.json"
    raw = _fetch_openf1("car_data", query, cache_name)
    if not raw:
        return pd.DataFrame()

    df = pd.DataFrame(raw)
    if "date" not in df.columns:
        return pd.DataFrame()

    df["Date"] = parse_dates(df["date"])
    rename_map = {"speed": "Speed", "throttle": "Throttle", "brake": "Brake", "n_gear": "Gear"}
    numeric_cols = list(rename_map.values())
    df = df.rename(columns=rename_map).reindex(columns=["Date"] + numeric_cols)
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    return df.dropna(subset=["Date", "Speed"]).sort_values("Date").reset_index(drop=True)


def load_lap_location(session, driver_number, start_dt, end_dt, lap_num):
    cache_name = f"location_{session.session_key}_{driver_number}_lap{lap_num}.json"
    df = _fetch_locations(session.session_key, start_dt, end_dt, 1.5, cache_name, driver_number)
    if df.empty:
        return pd.DataFrame()
    return df[["Date", "X", "Y"]].copy()


def load_race_lap_location(session, lap_num, start_dt, end_dt):
    cache_name = f"race_loc_{session.session_key}_lap{lap_num}.json"
    df = _fetch_locations(session.session_key, start_dt, end_dt, 1.0, cache_name)
    if df.empty or "driver_number" not in df.columns:
        return pd.DataFrame()

    df = add_driver_columns(df, session.driver_num_to_code, session.driver_teams)
    return df[["Date", "Driver", "DriverNumber", "X", "Y"]].copy()
