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