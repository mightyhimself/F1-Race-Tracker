from urllib.parse import urlencode

from flask import Blueprint, flash, redirect, render_template, request, url_for

from config import MAX_SEASON, MIN_SEASON
from data.loader import get_session_summary, get_sessions_for_event, load_session

analysis_bp = Blueprint("analysis", __name__)


def _extract_session_params():
    year_str = request.args.get("year", "").strip()
    gp = request.args.get("gp", "").strip()
    session_code = request.args.get("session", "").strip()

    if not year_str or not gp or not session_code:
        return None

    try:
        year = int(year_str)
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


@analysis_bp.route("/race-map")
def race_map():
    flash("2D Race Map is not implemented yet.", "info")
    return redirect("/")


@analysis_bp.route("/head-to-head")
def head_to_head():
    params = _extract_session_params()
    if params is None:
        return _missing_session_redirect()

    try:
        f1_session = load_session(params["year"], params["gp"], params["session"])
        summary = get_session_summary(f1_session)
    except Exception as exc:
        flash(f"Could not load session data: {exc}", "danger")
        return redirect(url_for("main.index"))

    query = urlencode({"year": params["year"], "gp": params["gp"], "session": params["session"]})
    dash_url = f"/dash/h2h/?{query}"

    return render_template(
        "head_to_head.html",
        selected=params,
        active_tab="head_to_head",
        summary=summary,
        dash_url=dash_url,
    )


@analysis_bp.route("/strategy")
def strategy():
    flash("Race Strategy & Pace is not implemented yet.", "info")
    return redirect("/")


@analysis_bp.route("/weekend")
def weekend_stats():
    flash("Weekend Statistics is not implemented yet.", "info")
    return redirect("/")