from flask import Blueprint, flash, redirect, render_template, request
from plotly.offline import get_plotlyjs_version

from charts.weekend_charts import build_top_speeds_chart
from data.loader import get_session_summary, get_sessions_for_event, load_session
from data.weekend_stats import (
    get_theoretical_best_laps,
    get_top_speeds,
    get_weather_summary,
)

analysis_bp = Blueprint("analysis", __name__)

PLOTLY_JS_CDN = f"https://cdn.plot.ly/plotly-{get_plotlyjs_version()}.min.js"


@analysis_bp.route("/race-map")
def race_map():
    flash("2D Race Map is not implemented yet.", "info")
    return redirect("/")


@analysis_bp.route("/head-to-head")
def head_to_head():
    flash("Head-to-Head Comparisons is not implemented yet.", "info")
    return redirect("/")


@analysis_bp.route("/strategy")
def strategy():
    flash("Race Strategy & Pace is not implemented yet.", "info")
    return redirect("/")


@analysis_bp.route("/weekend")
def weekend_stats():
    year_raw = request.args.get("year", "").strip()
    gp = request.args.get("gp", "").strip()
    session_code = request.args.get("session", "").strip()

    if not (year_raw and gp and session_code):
        flash("Please select a season, Grand Prix, and session first.", "warning")
        return redirect("/")

    try:
        year_int = int(year_raw)
    except ValueError:
        selected = {"year": year_raw, "gp": gp, "session": session_code, "weekend_sessions": []}
        return render_template(
            "weekend_stats.html",
            active_tab="weekend",
            selected=selected,
            error=f"Invalid season '{year_raw}'. Please choose a valid year.",
        )

    try:
        weekend_sessions = get_sessions_for_event(year_int, gp) or []
    except (ValueError, RuntimeError):
        weekend_sessions = []

    selected = {
        "year": str(year_int),
        "gp": gp,
        "session": session_code,
        "weekend_sessions": weekend_sessions,
    }

    try:
        session_data = load_session(year_int, gp, session_code)
    except (ValueError, RuntimeError) as exc:
        return render_template(
            "weekend_stats.html",
            active_tab="weekend",
            selected=selected,
            error=str(exc),
        )

    selected["session"] = session_data.session_code
    summary = get_session_summary(session_data)
    lap_stats = get_theoretical_best_laps(session_data)
    top_speeds_df = get_top_speeds(session_data)
    weather = get_weather_summary(session_data)
    top_speeds_chart = build_top_speeds_chart(top_speeds_df)

    top_speed_leader = None
    if not top_speeds_df.empty:
        first = top_speeds_df.iloc[0]
        top_speed_leader = {
            "driver": first["Driver"],
            "speed": int(round(float(first["SpeedST"]))),
        }

    return render_template(
        "weekend_stats.html",
        active_tab="weekend",
        selected=selected,
        summary=summary,
        lap_stats=lap_stats,
        top_speeds_chart=top_speeds_chart,
        top_speed_leader=top_speed_leader,
        weather=weather,
        plotly_js_cdn=PLOTLY_JS_CDN,
        error=None,
    )