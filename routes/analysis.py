from flask import Blueprint, flash, redirect

analysis_bp = Blueprint("analysis", __name__)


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
    flash("Weekend Statistics is not implemented yet.", "info")
    return redirect("/")