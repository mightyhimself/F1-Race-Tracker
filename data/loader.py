import json
import os
import time

import pandas as pd
import requests

from config import (
    MAX_SEASON,
    MIN_SEASON,
    OPENF1_BASE_URL,
    OPENF1_CACHE_DIR,
    SESSION_NAME_TO_CODE,
)

_last_request_time = 0.0


def init_cache():
    os.makedirs(OPENF1_CACHE_DIR, exist_ok=True)


def parse_utc_timestamp(value):
    if value is None or pd.isna(value):
        return None
    ts = pd.to_datetime(value, errors="coerce", utc=True, format="ISO8601")
    return None if pd.isna(ts) else ts


def _fetch_openf1(endpoint, params, cache_filename):
    global _last_request_time
    init_cache()
    cache_path = os.path.join(OPENF1_CACHE_DIR, cache_filename)

    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            pass

    url = f"{OPENF1_BASE_URL}/{endpoint}"
    last_error = None

    for _ in range(3):
        elapsed = time.time() - _last_request_time
        if _last_request_time > 0 and elapsed < 0.35:
            time.sleep(0.35 - elapsed)
        _last_request_time = time.time()

        try:
            response = requests.get(url, params=params, timeout=25)
        except requests.RequestException as exc:
            last_error = exc
            time.sleep(1.0)
            continue

        if response.status_code == 429 or response.status_code >= 500:
            last_error = f"HTTP {response.status_code}"
            time.sleep(1.0)
            continue

        if response.status_code == 404:
            return []

        if not response.ok:
            raise RuntimeError(f"Timing data request failed (HTTP {response.status_code}).")

        try:
            data = response.json()
        except ValueError:
            raise RuntimeError("Invalid JSON received from timing data service.")

        if not isinstance(data, list):
            detail = data.get("detail", str(data)) if isinstance(data, dict) else str(data)
            raise RuntimeError(f"Timing data service error: {detail}")

        if data:
            with open(cache_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh)

        return data

    raise RuntimeError(f"Could not reach timing data service: {last_error}")


def get_available_seasons():
    return list(range(MAX_SEASON, MIN_SEASON - 1, -1))


def get_events_for_year(year):
    year_int = int(year)
    meetings = _fetch_openf1("meetings", {"year": year_int}, f"meetings_{year_int}.json")
    meetings.sort(key=lambda m: m.get("date_start") or "")
    now_utc = pd.Timestamp.now(tz="UTC")
    events = []
    round_num = 0

    for meeting in meetings:
        name = str(meeting.get("meeting_name", "")).strip()
        if not name or "testing" in name.lower():
            continue

        round_num += 1
        start_ts = parse_utc_timestamp(meeting.get("date_start"))
        if start_ts is not None and start_ts > now_utc:
            continue

        events.append(
            {
                "round": round_num,
                "name": name,
                "country": str(meeting.get("country_name", "")),
                "location": str(meeting.get("location", "")),
                "date": start_ts.strftime("%Y-%m-%d") if start_ts is not None else "",
                "meeting_key": meeting.get("meeting_key"),
            }
        )

    return events


def _find_meeting(year, gp_name):
    year_int = int(year)
    target = str(gp_name).strip()
    meetings = _fetch_openf1("meetings", {"year": year_int}, f"meetings_{year_int}.json")
    for meeting in meetings:
        if str(meeting.get("meeting_name", "")).strip() == target:
            return meeting
    return None


def get_sessions_for_event(year, gp_name):
    meeting = _find_meeting(year, gp_name)
    if meeting is None:
        return None

    year_int = int(year)
    meeting_key = meeting.get("meeting_key")
    now_utc = pd.Timestamp.now(tz="UTC")
    all_sessions = _fetch_openf1("sessions", {"year": year_int}, f"sessions_{year_int}.json")
    matching = [s for s in all_sessions if s.get("meeting_key") == meeting_key]
    matching.sort(key=lambda s: s.get("date_start") or "")

    sessions = []
    for s in matching:
        session_name = str(s.get("session_name", "")).strip()
        if not session_name:
            continue

        start_ts = parse_utc_timestamp(s.get("date_start"))
        if start_ts is not None and start_ts > now_utc:
            continue

        sessions.append(
            {
                "code": SESSION_NAME_TO_CODE.get(session_name, session_name),
                "name": session_name,
                "session_key": s.get("session_key"),
            }
        )

    return sessions



_session_cache = {}
SESSION_CACHE_MAX_SIZE = 3
SESSION_CODE_TO_NAME = {code: name for name, code in SESSION_NAME_TO_CODE.items()}


class SessionData:

    def __init__(
        self,
        session_key,
        year,
        gp_name,
        session_code,
        session_name,
        country="",
        location="",
        date_start="",
        driver_colors=None,
        driver_teams=None,
        driver_num_to_code=None,
        laps=None,
        weather_data=None,
    ):
        self.session_key = session_key
        self.year = year
        self.gp_name = gp_name
        self.session_code = session_code
        self.session_name = session_name
        self.country = country
        self.location = location
        self.date_start = date_start
        self.driver_colors = driver_colors if driver_colors is not None else {}
        self.driver_teams = driver_teams if driver_teams is not None else {}
        self.driver_num_to_code = driver_num_to_code if driver_num_to_code is not None else {}
        self.laps = laps if laps is not None else pd.DataFrame()
        self.weather_data = weather_data if weather_data is not None else pd.DataFrame()


def find_session_info(year, gp_name, session_code):
    meeting = _find_meeting(year, gp_name)
    if meeting is None:
        raise ValueError(f"Grand Prix '{gp_name}' was not found in the {year} season.")

    year_int = int(year)
    text = str(session_code).strip()
    target_code = SESSION_NAME_TO_CODE.get(text, text.upper())
    all_sessions = _fetch_openf1("sessions", {"year": year_int}, f"sessions_{year_int}.json")

    for s in all_sessions:
        if s.get("meeting_key") != meeting.get("meeting_key"):
            continue
        s_name = str(s.get("session_name", "")).strip()
        if SESSION_NAME_TO_CODE.get(s_name, s_name).upper() == target_code:
            return meeting, s

    raise ValueError(f"Session '{target_code}' was not found for {gp_name} ({year}).")


def _normalize_color(raw_hex):
    if not raw_hex:
        return "#FFFFFF"
    cleaned = str(raw_hex).strip().lstrip("#")
    return f"#{cleaned.upper()}" if len(cleaned) == 6 else "#FFFFFF"


def _build_drivers_info(raw_drivers):
    if not raw_drivers:
        return {}, {}, {}

    df = pd.DataFrame(raw_drivers)
    colors, teams, num_to_code = {}, {}, {}

    for _, row in df.iterrows():
        num, code = row.get("driver_number"), row.get("name_acronym")
        if pd.isna(num) or pd.isna(code):
            continue
        code_str = str(code).strip().upper()
        num_to_code[int(num)] = code_str
        raw_team = row.get("team_name")
        teams[code_str] = str(raw_team).strip() if pd.notna(raw_team) else ""
        colors[code_str] = _normalize_color(row.get("team_colour"))

    return colors, teams, num_to_code


def _build_laps_df(raw_laps, num_to_code, teams):
    if not raw_laps:
        return pd.DataFrame()

    df = pd.DataFrame(raw_laps)
    if "driver_number" not in df.columns:
        return pd.DataFrame()

    df["DriverNumber"] = pd.to_numeric(df["driver_number"], errors="coerce")
    df = df.dropna(subset=["DriverNumber"]).copy()
    df["DriverNumber"] = df["DriverNumber"].astype(int)
    df["Driver"] = df["DriverNumber"].map(num_to_code).fillna(df["DriverNumber"].astype(str))
    df["Team"] = df["Driver"].map(teams).fillna("")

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
    for src, dst in rename_map.items():
        df[dst] = df[src] if src in df.columns else pd.NA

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
        df["Date"] = pd.to_datetime(df["date"], errors="coerce", utc=True, format="ISO8601")
        df = df.dropna(subset=["Date"]).sort_values("Date").reset_index(drop=True)
        start_time = df["Date"].iloc[0]
        df["TimeMin"] = (df["Date"] - start_time).dt.total_seconds() / 60.0
    else:
        df["Date"] = pd.NaT
        df["TimeMin"] = range(len(df))

    for src, dst in (
        ("track_temperature", "TrackTemp"),
        ("air_temperature", "AirTemp"),
        ("humidity", "Humidity"),
        ("wind_speed", "WindSpeed"),
        ("rainfall", "Rainfall"),
    ):
        df[dst] = pd.to_numeric(df[src], errors="coerce") if src in df.columns else pd.NA

    # Filter isolated sensor glitches where TrackTemp drops to 0.0 during a warm session
    if (df["TrackTemp"].dropna() > 0).any():
        df.loc[df["TrackTemp"] <= 0, "TrackTemp"] = pd.NA

    return df[["Date", "TimeMin", "TrackTemp", "AirTemp", "Humidity", "WindSpeed", "Rainfall"]].copy()


def load_session(year, gp, session_type):
    year_int = int(year)
    gp_name = str(gp).strip()
    text = str(session_type).strip()
    session_code = SESSION_NAME_TO_CODE.get(text, text.upper())
    cache_key = (year_int, gp_name, session_code)

    if cache_key in _session_cache:
        session_data = _session_cache.pop(cache_key)
        _session_cache[cache_key] = session_data
        return session_data

    meeting, session_meta = find_session_info(year_int, gp_name, session_code)
    session_key = int(session_meta["session_key"])
    session_name = str(session_meta.get("session_name") or SESSION_CODE_TO_NAME.get(session_code, session_code))

    raw_drivers = _fetch_openf1("drivers", {"session_key": session_key}, f"drivers_{session_key}.json")
    raw_laps = _fetch_openf1("laps", {"session_key": session_key}, f"laps_{session_key}.json")
    raw_weather = _fetch_openf1("weather", {"session_key": session_key}, f"weather_{session_key}.json")

    driver_colors, driver_teams, num_to_code = _build_drivers_info(raw_drivers)
    laps_df = _build_laps_df(raw_laps, num_to_code, driver_teams)
    weather_df = _build_weather_df(raw_weather)

    if laps_df.empty and weather_df.empty:
        raise RuntimeError(f"No timing or weather data is available yet for {gp_name} - {session_name} ({year_int}).")

    session_data = SessionData(
        session_key=session_key,
        year=year_int,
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

    if len(_session_cache) >= SESSION_CACHE_MAX_SIZE:
        oldest_key = list(_session_cache.keys())[0]
        del _session_cache[oldest_key]
    _session_cache[cache_key] = session_data

    return session_data


def get_session_summary(session):
    date_ts = parse_utc_timestamp(session.date_start)
    laps = session.laps

    total_laps = 0
    if not laps.empty and "LapNumber" in laps.columns:
        max_lap = laps["LapNumber"].max()
        total_laps = int(max_lap) if pd.notna(max_lap) else 0

    num_drivers = len(session.driver_num_to_code)
    if num_drivers == 0 and not laps.empty and "Driver" in laps.columns:
        num_drivers = int(laps["Driver"].nunique())

    return {
        "event_name": session.gp_name,
        "country": session.country,
        "location": session.location,
        "year": session.year,
        "session_name": session.session_name,
        "date": date_ts.strftime("%Y-%m-%d") if date_ts is not None else "",
        "num_drivers": num_drivers,
        "total_laps": total_laps,
    }
