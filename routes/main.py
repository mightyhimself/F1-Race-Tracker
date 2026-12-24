from flask import Blueprint, jsonify, render_template, request

from config import MAX_SEASON, MIN_SEASON
from data.loader import (
    get_available_seasons,
    get_events_for_year,
    get_sessions_for_event,
)

main_bp = Blueprint("main", __name__)


def _parse_year(year_str):
    try:
        year = int(year_str)
    except ValueError:
        return None, "Invalid year parameter."

    if year < MIN_SEASON or year > MAX_SEASON:
        return None, f"Year must be between {MIN_SEASON} and {MAX_SEASON}."

    return year, None


@main_bp.route("/")
def index():
    seasons = get_available_seasons()
    selected = {
        "year": request.args.get("year", "").strip(),
        "gp": request.args.get("gp", "").strip(),
        "session": request.args.get("session", "").strip(),
    }
    return render_template("index.html", seasons=seasons, selected=selected)


@main_bp.route("/api/events")
def api_events():
    year, error_msg = _parse_year(request.args.get("year", "").strip())
    if error_msg:
        return jsonify({"error": error_msg}), 400

    try:
        events = get_events_for_year(year)
        return jsonify({"events": events})
    except Exception as error:
        return jsonify({"error": f"Failed to load event schedule: {error}"}), 500


@main_bp.route("/api/sessions")
def api_sessions():
    year, error_msg = _parse_year(request.args.get("year", "").strip())
    if error_msg:
        return jsonify({"error": error_msg}), 400

    gp_name = request.args.get("gp", "").strip()
    if not gp_name:
        return jsonify({"error": "Missing Grand Prix name (gp)."}), 400

    try:
        sessions = get_sessions_for_event(year, gp_name)
    except Exception as error:
        return jsonify({"error": f"Failed to load sessions: {error}"}), 500

    if sessions is None:
        return jsonify({"error": f"Grand Prix '{gp_name}' not found in {year}."}), 404

    return jsonify({"sessions": sessions})
