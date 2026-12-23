from urllib.parse import urlencode

from flask import Blueprint, flash, redirect, render_template, request, url_for
from plotly.offline import get_plotlyjs_version

from charts.weekend_charts import build_top_speeds_chart
from config import MAX_SEASON, MIN_SEASON, RACE_MAP_SESSIONS
from data.loader import get_session_summary, get_sessions_for_event, load_session
from data.weekend_stats import (
    get_theoretical_best_laps,
    get_top_speed_leader,
    get_top_speeds,
    get_weather_summary,
)

analysis_bp = Blueprint("analysis", __name__)

PLOTLY_JS_CDN = f"https://cdn.plot.ly/plotly-{get_plotlyjs_version()}.min.js"


def _extract_session_params():
    year = request.args.get("year", "").strip()
    gp = request.args.get("gp", "").strip()
    session_code = request.args.get("session", "").strip()

    if not year or not gp or not session_code:
        return None

    try:
        year = int(year)
    except ValueError:
        return None

    if year < MIN_SEASON or year > MAX_SEASON:
        return None

    try:
        weekend_sessions = get_sessions_for_event(year, gp) or []
    except Exception:
        weekend_sessions = []

    return {
        "year": year,
        "gp": gp,
        "session": session_code,
        "weekend_sessions": weekend_sessions,
    }


def _missing_session_redirect():
    flash("Please select a Season, Grand Prix, and Session first.", "warning")
    return redirect(url_for("main.index"))


def _render_dash_page(params, template, active_tab, dash_path):
    try:
        session = load_session(params["year"], params["gp"], params["session"])
        summary = get_session_summary(session)
    except Exception as error:
        flash(f"Could not load session data: {error}", "danger")
        return redirect(url_for("main.index"))

    query = urlencode({"year": params["year"], "gp": params["gp"], "session": params["session"]})

    return render_template(
        template,
        selected=params,
        active_tab=active_tab,
        summary=summary,
        dash_url=f"{dash_path}?{query}",
    )


@analysis_bp.route("/race-map")
def race_map():
    params = _extract_session_params()
    if params is None:
        return _missing_session_redirect()

    if params["session"].upper() not in RACE_MAP_SESSIONS:
        flash("2D Race Map is only available for Race and Sprint sessions.", "warning")
        return redirect(
            url_for(
                "analysis.head_to_head",
                year=params["year"],
                gp=params["gp"],
                session=params["session"],
            )
        )

    return _render_dash_page(params, "race_map.html", "race_map", "/dash/race-map/")


@analysis_bp.route("/head-to-head")
def head_to_head():
    params = _extract_session_params()
    if params is None:
        return _missing_session_redirect()

    return _render_dash_page(params, "head_to_head.html", "head_to_head", "/dash/h2h/")


@analysis_bp.route("/strategy")
def strategy():
    flash("Race Strategy & Pace is not implemented yet.", "info")
    return redirect("/")


def show_error(selected, message):
    return render_template(
        "weekend_stats.html",
        active_tab="weekend",
        selected=selected,
        error=message,
    )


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
        return show_error(selected, f"Invalid season '{year_raw}'. Please choose a valid year.")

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
        return show_error(selected, str(exc))

    selected["session"] = session_data.session_code
    summary = get_session_summary(session_data)
    lap_stats = get_theoretical_best_laps(session_data)
    top_speeds = get_top_speeds(session_data)
    top_speed_leader = get_top_speed_leader(top_speeds)
    weather = get_weather_summary(session_data)
    top_speeds_chart = build_top_speeds_chart(top_speeds)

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