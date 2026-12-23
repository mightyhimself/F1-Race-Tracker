import pandas as pd

from charts.theme import get_compound_color, get_driver_color
from data.loader import (
    fetch_positions,
    fetch_race_control,
    fetch_session_result,
    fetch_stints,
)
from data.weekend_stats import format_lap_time

QUALIFYING_SESSIONS = {"Q", "SQ", "SS"}
RACE_SESSIONS = {"R", "S"}
FINISHER_LAP_RATIO = 0.85


def is_race_session(session):
    return session.session_code in RACE_SESSIONS


def is_qualifying_session(session):
    return session.session_code in QUALIFYING_SESSIONS


def get_qualifying_prefix(session):
    return "SQ" if session.session_code in {"SQ", "SS"} else "Q"


def get_qualifying_cutoffs(session):
    q2_size = 16 if int(session.year) >= 2026 else 15
    return q2_size, 10


def get_laps_completed(laps):
    if laps.empty:
        return {}
    laps = laps.dropna(subset=["LapNumber"])
    return laps.groupby("Driver")["LapNumber"].max().astype(int).to_dict()


def load_stints_df(session):
    raw = fetch_stints(session.session_key)
    if raw.empty or "driver_number" not in raw.columns or "lap_start" not in raw.columns:
        return pd.DataFrame()

    df = raw.copy()
    for col in ("driver_number", "stint_number", "lap_start", "lap_end"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = pd.NA
    df = df.dropna(subset=["driver_number", "lap_start"])
    if df.empty:
        return pd.DataFrame()

    df["Driver"] = [session.driver_num_to_code.get(int(n), str(int(n))) for n in df["driver_number"]]
    df["Team"] = [session.driver_teams.get(code, "") for code in df["Driver"]]
    df["StintNumber"] = df["stint_number"].fillna(1).astype(int)
    df["LapStart"] = df["lap_start"].astype(int)

    laps_done = get_laps_completed(session.laps)
    lap_ends = []
    for _, row in df.iterrows():
        start = int(row["LapStart"])
        if pd.notna(row["lap_end"]):
            end = int(row["lap_end"])
        else:
            end = laps_done.get(row["Driver"], start)
        lap_ends.append(max(start, end))

    df["LapEnd"] = lap_ends
    df["StintLength"] = df["LapEnd"] - df["LapStart"] + 1

    if "compound" in df.columns:
        df["Compound"] = df["compound"].fillna("UNKNOWN").astype(str).str.strip().str.upper()
        df["Compound"] = df["Compound"].replace("", "UNKNOWN")
    else:
        df["Compound"] = "UNKNOWN"

    return df[["Driver", "Team", "StintNumber", "LapStart", "LapEnd", "StintLength", "Compound"]].reset_index(drop=True)


def load_positions_df(session):
    raw = fetch_positions(session.session_key)
    if raw.empty or "date" not in raw.columns or "driver_number" not in raw.columns or "position" not in raw.columns:
        return pd.DataFrame()

    df = raw.copy()
    df["Date"] = pd.to_datetime(df["date"], errors="coerce", utc=True, format="ISO8601")
    df["Position"] = pd.to_numeric(df["position"], errors="coerce")
    df["DriverNumber"] = pd.to_numeric(df["driver_number"], errors="coerce")
    df = df.dropna(subset=["Date", "DriverNumber", "Position"]).sort_values("Date")
    if df.empty:
        return pd.DataFrame()

    df["Position"] = df["Position"].astype(int)
    df["Driver"] = [session.driver_num_to_code.get(int(n), str(int(n))) for n in df["DriverNumber"]]
    return df[["Date", "Driver", "Position"]].reset_index(drop=True)


def get_chequered_flags(session):
    raw = fetch_race_control(session.session_key)
    if raw.empty or "flag" not in raw.columns:
        return []

    flags = raw[raw["flag"] == "CHEQUERED"]
    dates = pd.to_datetime(flags["date"], errors="coerce", utc=True, format="ISO8601")
    return sorted(dates.dropna().tolist())


def parse_segment_time(durations, index):
    if not isinstance(durations, list) or index >= len(durations):
        return None
    val = durations[index]
    if not isinstance(val, (int, float)) or pd.isna(val) or val <= 0:
        return None
    return float(val)


def load_results(session):
    raw = fetch_session_result(session.session_key)
    if not raw:
        return []

    results = []
    for item in raw:
        num = item.get("driver_number")
        if num is None:
            continue
        pos = item.get("position")
        code = session.driver_num_to_code.get(int(num), str(int(num)))
        durations = item.get("duration")
        results.append(
            {
                "driver": code,
                "position": int(pos) if pos is not None else None,
                "team": session.driver_teams.get(code, ""),
                "color": get_driver_color(code, session),
                "q1": parse_segment_time(durations, 0),
                "q2": parse_segment_time(durations, 1),
                "q3": parse_segment_time(durations, 2),
            }
        )

    results.sort(key=lambda r: r["position"] if r["position"] is not None else 999)
    return results


def detect_qualifying_segments(session):
    prefix = get_qualifying_prefix(session)
    laps = session.laps
    if laps.empty:
        return {}

    df = laps.copy()
    df["StartDt"] = pd.to_datetime(df["DateStart"], errors="coerce", utc=True, format="ISO8601")
    df = df.dropna(subset=["StartDt", "LapNumber"]).sort_values("StartDt").reset_index(drop=True)
    if df.empty:
        return {}

    t0 = df["StartDt"].iloc[0]
    cutoffs = []
    for ts in get_chequered_flags(session):
        if ts < t0:
            continue
        if not cutoffs or (ts - cutoffs[-1]).total_seconds() >= 300:
            cutoffs.append(ts)
    cutoffs = cutoffs[:2]

    if len(cutoffs) < 2:
        start_times = df["StartDt"].tolist()
        gaps = []
        for i in range(len(start_times) - 1):
            gap_sec = (start_times[i + 1] - start_times[i]).total_seconds()
            if gap_sec > 240:
                gaps.append((gap_sec, start_times[i]))
        gaps.sort(reverse=True)
        if len(gaps) >= 2:
            cutoffs = sorted(
                [gaps[0][1] + pd.Timedelta(seconds=1), gaps[1][1] + pd.Timedelta(seconds=1)]
            )

    if len(cutoffs) < 2:
        return {}

    lap_segments = {}
    for _, row in df.iterrows():
        key = (row["Driver"], int(row["LapNumber"]))
        if row["StartDt"] <= cutoffs[0]:
            lap_segments[key] = f"{prefix}1"
        elif row["StartDt"] <= cutoffs[1]:
            lap_segments[key] = f"{prefix}2"
        else:
            lap_segments[key] = f"{prefix}3"

    return lap_segments


def get_driver_order(session, positions_df, results):
    laps = session.laps

    if (is_race_session(session) or is_qualifying_session(session)) and results:
        return [r["driver"] for r in results]

    if is_race_session(session) and positions_df is not None and not positions_df.empty:
        last_positions = positions_df.groupby("Driver")["Position"].last()
        laps_done = get_laps_completed(laps)
        max_race_lap = max(laps_done.values(), default=0)
        min_finisher_laps = max_race_lap * FINISHER_LAP_RATIO

        finishers = []
        dnfs = []
        for drv, pos in last_positions.items():
            completed = laps_done.get(drv, 0)
            if completed < min_finisher_laps:
                dnfs.append((-completed, pos, drv))
            else:
                finishers.append((pos, drv))

        finishers.sort()
        dnfs.sort()
        return [drv for _, drv in finishers] + [drv for _, _, drv in dnfs]

    if laps.empty:
        return []
    valid = laps[laps["LapTime"] > 0]
    if valid.empty:
        return []
    best = valid.groupby("Driver", as_index=False)["LapTime"].min().sort_values(["LapTime", "Driver"])
    return best["Driver"].tolist()


def get_stint_segment(drv, lap_start, lap_end, lap_segments):
    found = []
    for lap_num in range(lap_start, lap_end + 1):
        seg = lap_segments.get((drv, lap_num))
        if seg and seg not in found:
            found.append(seg)

    if not found:
        return ""
    if len(found) == 1:
        return found[0]
    return f"{found[0]}–{found[-1]}"


def get_tyre_strategy(session, stints_df, base_order):
    if stints_df is None or stints_df.empty:
        return pd.DataFrame(), [], None

    df = stints_df.copy()
    df["Color"] = df["Compound"].map(get_compound_color)

    if is_qualifying_session(session):
        lap_segments = detect_qualifying_segments(session)
        labels = []
        for _, row in df.iterrows():
            labels.append(
                get_stint_segment(row["Driver"], int(row["LapStart"]), int(row["LapEnd"]), lap_segments)
            )
        df["Segment"] = labels
    else:
        df["Segment"] = ""

    present_drivers = set(df["Driver"])
    driver_order = [d for d in base_order if d in present_drivers]
    for d in sorted(present_drivers):
        if d not in driver_order:
            driver_order.append(d)

    known_df = df[df["Compound"] != "UNKNOWN"]
    stats_df = known_df if not known_df.empty else df
    compound_laps = stats_df.groupby("Compound")["StintLength"].sum()
    most_used_compound = compound_laps.idxmax()

    longest_row = df.sort_values("StintLength", ascending=False).iloc[0]
    summary = {
        "most_used_compound": most_used_compound,
        "most_used_color": get_compound_color(most_used_compound),
        "longest_stint": {
            "driver": longest_row["Driver"],
            "laps": int(longest_row["StintLength"]),
            "compound": longest_row["Compound"],
            "color": longest_row["Color"],
        },
        "total_stints": len(df),
    }

    return df, driver_order, summary


def get_race_pace_data(session, stints_df, threshold=1.07):
    laps = session.laps
    if laps.empty:
        return pd.DataFrame(), [], None

    df = laps.dropna(subset=["LapTime", "LapNumber"])
    df = df[df["LapTime"] > 0]
    if "IsPitOutLap" in df.columns:
        df = df[~df["IsPitOutLap"].fillna(False).astype(bool)]
    if df.empty:
        return pd.DataFrame(), [], None

    fastest_lap = df["LapTime"].min()
    quick = df[df["LapTime"] <= fastest_lap * threshold]

    min_laps = max(5, len(df) // 5)
    if len(quick) < min_laps:
        threshold = 1.15
        quick = df[df["LapTime"] <= fastest_lap * threshold]

    if quick.empty:
        return pd.DataFrame(), [], None

    quick = quick.copy()
    compound_lookup = {}
    if stints_df is not None and not stints_df.empty:
        for _, stint in stints_df.iterrows():
            for lap_num in range(int(stint["LapStart"]), int(stint["LapEnd"]) + 1):
                compound_lookup[(stint["Driver"], lap_num)] = stint["Compound"]

    compounds = []
    for _, row in quick.iterrows():
        compounds.append(compound_lookup.get((row["Driver"], int(row["LapNumber"])), "UNKNOWN"))

    quick["Compound"] = compounds
    quick["Color"] = [get_driver_color(d, session) for d in quick["Driver"]]
    quick["LapTimeStr"] = [format_lap_time(t) for t in quick["LapTime"]]

    medians = quick.groupby("Driver")["LapTime"].median().sort_values()
    driver_order = medians.index.tolist()

    fastest_drv = driver_order[0]
    summary = {
        "fastest_driver": fastest_drv,
        "fastest_median_str": format_lap_time(medians.iloc[0]),
        "fastest_color": get_driver_color(fastest_drv, session),
        "quick_lap_count": len(quick),
        "threshold_pct": int(round(threshold * 100)),
    }

    return quick, driver_order, summary


def get_qualifying_progression(session, results):
    prefix = get_qualifying_prefix(session)
    rows = []

    for item in results:
        if item["q1"] is None and item["q2"] is None and item["q3"] is None:
            continue
        rows.append(
            {
                "Driver": item["driver"],
                "Position": item["position"],
                "Team": item["team"],
                "Color": item["color"],
                "Q1": item["q1"],
                "Q2": item["q2"],
                "Q3": item["q3"],
            }
        )

    if not rows:
        return pd.DataFrame(), None

    prog_df = pd.DataFrame(rows)

    biggest_gain = None
    for _, row in prog_df.iterrows():
        final_t = row["Q3"] if pd.notna(row["Q3"]) else row["Q2"]
        if pd.isna(row["Q1"]) or pd.isna(final_t):
            continue
        gain_sec = row["Q1"] - final_t
        if biggest_gain is None or gain_sec > biggest_gain["sec"]:
            label_end = f"{prefix}3" if pd.notna(row["Q3"]) else f"{prefix}2"
            biggest_gain = {
                "driver": row["Driver"],
                "sec": gain_sec,
                "gain_str": f"{'-' if gain_sec >= 0 else '+'}{abs(gain_sec):.3f}s",
                "range_label": f"{prefix}1 → {label_end}",
                "color": row["Color"],
            }

    return prog_df, {"biggest_gain": biggest_gain}


def get_lap_end_times(drv_laps):
    ordered = drv_laps.sort_values("LapNumber")
    lap_nums = ordered["LapNumber"].astype(int).tolist()
    starts = ordered["StartDt"].tolist()
    lap_times = ordered["LapTime"].tolist()

    ends = []
    for i in range(len(lap_nums)):
        if pd.notna(starts[i]) and pd.notna(lap_times[i]) and lap_times[i] > 0:
            ends.append((lap_nums[i], starts[i] + pd.Timedelta(seconds=lap_times[i])))
        elif i + 1 < len(lap_nums) and lap_nums[i + 1] == lap_nums[i] + 1 and pd.notna(starts[i + 1]):
            ends.append((lap_nums[i], starts[i + 1]))
    return ends


def get_grid_position(pos_dates, pos_vals, start_ts):
    grid_pos = pos_vals[0]
    if pd.isna(start_ts):
        return grid_pos
    for date, pos in zip(pos_dates, pos_vals):
        if date > start_ts:
            break
        grid_pos = pos
    return grid_pos


def get_driver_positions(drv, drv_pos, lap_ends, start_ts, final_pos, min_finisher_laps):
    if not lap_ends:
        return []

    pos_dates = drv_pos["Date"].tolist()
    pos_vals = drv_pos["Position"].tolist()

    rows = [{"Driver": drv, "LapNumber": 0, "Position": get_grid_position(pos_dates, pos_vals, start_ts)}]

    pos_idx = 0
    for idx, (lap_num, end_dt) in enumerate(lap_ends):
        cutoff = end_dt + pd.Timedelta(seconds=2)
        while pos_idx + 1 < len(pos_dates) and pos_dates[pos_idx + 1] <= cutoff:
            pos_idx += 1

        is_last_lap = idx == len(lap_ends) - 1
        if is_last_lap and lap_num >= min_finisher_laps:
            pos_val = final_pos.get(drv, pos_vals[-1])
        else:
            pos_val = pos_vals[pos_idx]

        rows.append({"Driver": drv, "LapNumber": lap_num, "Position": pos_val})

    return rows


def find_biggest_mover(pos_df, laps_done, min_finisher_laps, session):
    movers = []
    for drv, grp in pos_df.groupby("Driver"):
        grp = grp.sort_values("LapNumber")
        start_pos = grp["Position"].iloc[0]
        end_pos = grp["Position"].iloc[-1]
        movers.append(
            {
                "driver": drv,
                "start_pos": start_pos,
                "end_pos": end_pos,
                "gain": start_pos - end_pos,
                "color": get_driver_color(drv, session),
            }
        )

    finishers = [m for m in movers if laps_done.get(m["driver"], 0) >= min_finisher_laps]
    if not finishers:
        finishers = movers

    best = None
    for mover in finishers:
        if best is None or mover["gain"] > best["gain"]:
            best = mover
        elif mover["gain"] == best["gain"] and mover["end_pos"] < best["end_pos"]:
            best = mover
    return best


def build_race_position_series(session, positions_df, results):
    if positions_df is None or positions_df.empty or session.laps.empty:
        return pd.DataFrame(), "LapNumber", None

    laps = session.laps.dropna(subset=["LapNumber"]).copy()
    laps["StartDt"] = pd.to_datetime(laps["DateStart"], errors="coerce", utc=True, format="ISO8601")
    lap_ends_by_driver = {
        drv: get_lap_end_times(laps[laps["Driver"] == drv])
        for drv in positions_df["Driver"].unique()
    }
    laps_done = {drv: ends[-1][0] for drv, ends in lap_ends_by_driver.items() if ends}
    min_finisher_laps = max(laps_done.values(), default=0) * FINISHER_LAP_RATIO
    start_ts = pd.to_datetime(session.date_start, errors="coerce", utc=True, format="ISO8601")

    final_pos = {}
    for item in results:
        if item["position"] is not None:
            final_pos[item["driver"]] = item["position"]

    rows = []
    for drv, drv_pos in positions_df.groupby("Driver"):
        rows += get_driver_positions(
            drv,
            drv_pos.sort_values("Date"),
            lap_ends_by_driver[drv],
            start_ts,
            final_pos,
            min_finisher_laps,
        )

    if not rows:
        return pd.DataFrame(), "LapNumber", None

    pos_df = pd.DataFrame(rows).drop_duplicates(subset=["Driver", "LapNumber"], keep="last")
    pos_df = pos_df.sort_values(["Driver", "LapNumber"]).reset_index(drop=True)

    summary = {"biggest_gainer": find_biggest_mover(pos_df, laps_done, min_finisher_laps, session)}
    return pos_df, "LapNumber", summary


def append_rank_snapshot(snapshots, best_times, x_col, x_val):
    ranked = sorted(best_times.items(), key=lambda item: (item[1], item[0]))
    for pos, (d_code, d_best) in enumerate(ranked, start=1):
        snapshots.append(
            {
                "Driver": d_code,
                x_col: x_val,
                "Position": pos,
                "BestLapStr": format_lap_time(d_best),
            }
        )
    return ranked


def build_running_leaderboard(session):
    laps = session.laps
    if laps.empty:
        return pd.DataFrame(), "TimeMin", None

    df = laps.dropna(subset=["LapTime"])
    df = df[df["LapTime"] > 0].copy()
    if df.empty:
        return pd.DataFrame(), "TimeMin", None

    if df["DateStart"].notna().any():
        df["StartDt"] = pd.to_datetime(df["DateStart"], errors="coerce", utc=True, format="ISO8601")
        df = df.dropna(subset=["StartDt"]).copy()
        df["EndDt"] = df["StartDt"] + pd.to_timedelta(df["LapTime"], unit="s")
        t0 = df["StartDt"].min()
        df["TimeMin"] = (df["EndDt"] - t0).dt.total_seconds() / 60.0
        df = df.sort_values("EndDt").reset_index(drop=True)
        x_col = "TimeMin"
    else:
        df["LapNumber"] = df["LapNumber"].fillna(0).astype(int)
        df = df.sort_values(["LapNumber", "Driver"]).reset_index(drop=True)
        x_col = "LapNumber"

    best_times = {}
    snapshots = []
    for _, row in df.iterrows():
        drv = row["Driver"]
        if drv in best_times and row["LapTime"] >= best_times[drv]:
            continue
        best_times[drv] = row["LapTime"]
        append_rank_snapshot(snapshots, best_times, x_col, row[x_col])

    if not snapshots:
        return pd.DataFrame(), x_col, None

    final_ranked = append_rank_snapshot(snapshots, best_times, x_col, df[x_col].max())

    pos_df = pd.DataFrame(snapshots).drop_duplicates(subset=["Driver", x_col], keep="last")
    pos_df = pos_df.sort_values(["Driver", x_col]).reset_index(drop=True)

    leader_code, leader_time = final_ranked[0]
    summary = {
        "leader": {
            "driver": leader_code,
            "best_lap_str": format_lap_time(leader_time),
            "color": get_driver_color(leader_code, session),
        }
    }
    return pos_df, x_col, summary


def get_session_leader(session, results):
    if results:
        top = results[0]
        best_t = top["q3"] or top["q2"] or top["q1"]
        if best_t is not None:
            return {
                "driver": top["driver"],
                "best_lap_str": format_lap_time(best_t),
                "color": top["color"],
            }

    if session.laps.empty:
        return None
    valid = session.laps.dropna(subset=["LapTime"])
    valid = valid[valid["LapTime"] > 0]
    if valid.empty:
        return None

    best_row = valid.sort_values("LapTime").iloc[0]
    drv = best_row["Driver"]
    return {
        "driver": drv,
        "best_lap_str": format_lap_time(best_row["LapTime"]),
        "color": get_driver_color(drv, session),
    }


def get_qualifying_segment_gaps(results, segment_num):
    entries = []
    for item in results:
        t_val = item[f"q{segment_num}"]
        if t_val is not None:
            entries.append(
                {
                    "Driver": item["driver"],
                    "Team": item["team"],
                    "Color": item["color"],
                    "BestTime": t_val,
                }
            )

    if not entries:
        return pd.DataFrame()

    entries.sort(key=lambda e: (e["BestTime"], e["Driver"]))
    fastest_time = entries[0]["BestTime"]

    for pos, entry in enumerate(entries, start=1):
        gap = entry["BestTime"] - fastest_time
        entry["SegmentPos"] = pos
        entry["Label"] = f"P{pos:02d}  {entry['Driver']}"
        entry["Gap"] = gap
        entry["BestTimeStr"] = format_lap_time(entry["BestTime"])
        entry["GapStr"] = "0.000s" if gap < 0.0005 else f"+{gap:.3f}s"

    return pd.DataFrame(entries)


def get_position_changes(session, positions_df, results):
    if is_race_session(session):
        return build_race_position_series(session, positions_df, results)
    return build_running_leaderboard(session)
