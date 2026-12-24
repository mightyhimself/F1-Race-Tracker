from urllib.parse import urlencode

from flask import Blueprint, flash, redirect, render_template, request, url_for
from plotly.offline import get_plotlyjs_version

from charts.strategy_charts import (
    build_position_changes_chart,
    build_qualifying_gap_chart,
    build_qualifying_progression_chart,
    build_race_pace_chart,
    build_tyre_strategy_chart,
)
from charts.weekend_charts import build_top_speeds_chart
from config import MAX_SEASON, MIN_SEASON, RACE_SESSIONS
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

    if params["session"].upper() not in RACE_SESSIONS:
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
    from data.strategy import (
        get_position_changes,
        get_driver_order,
        get_qualifying_cutoffs,
        get_qualifying_prefix,
        get_qualifying_progression,
        get_qualifying_segment_gaps,
        get_race_pace_data,
        get_session_leader,
        get_tyre_strategy,
        is_qualifying_session,
        is_race_session,
        load_positions_df,
        load_results,
        load_stints_df,
    )

    year_raw = request.args.get("year", "").strip()
    gp = request.args.get("gp", "").strip()
    session_code = request.args.get("session", "").strip()

    if not (year_raw and gp and session_code):
        flash("Please select a season, Grand Prix, and session first.", "warning")
        return redirect("/")

    if not year_raw.isdigit():
        selected = {"year": year_raw, "gp": gp, "session": session_code, "weekend_sessions": []}
        return render_template(
            "strategy.html",
            active_tab="strategy",
            selected=selected,
            error=f"Invalid season '{year_raw}'. Please choose a valid year.",
        )

    year_int = int(year_raw)
    selected = {
        "year": str(year_int),
        "gp": gp,
        "session": session_code,
        "weekend_sessions": [],
    }

    try:
        selected["weekend_sessions"] = get_sessions_for_event(year_int, gp) or []
        session_data = load_session(year_int, gp, session_code)
        selected["session"] = session_data.session_code
        summary = get_session_summary(session_data)

        is_qualifying = is_qualifying_session(session_data)
        is_race = is_race_session(session_data)
        quali_prefix = get_qualifying_prefix(session_data)
        q2_size, q3_size = get_qualifying_cutoffs(session_data)
        q1_size = summary["num_drivers"] or (22 if int(session_data.year) >= 2026 else 20)

        stints_df = load_stints_df(session_data)
        positions_df = load_positions_df(session_data) if is_race else None
        results = load_results(session_data) if (is_qualifying or is_race) else []

        base_order = get_driver_order(session_data, positions_df, results)
        stints_chart_df, strategy_order, strategy_summary = get_tyre_strategy(
            session_data,
            stints_df,
            base_order,
        )
        strategy_html = build_tyre_strategy_chart(
            stints_chart_df,
            strategy_order,
            quali_prefix=quali_prefix if is_qualifying else None,
            q2_size=q2_size,
            q3_size=q3_size,
        )

        ctx = {
            "active_tab": "strategy",
            "selected": selected,
            "summary": summary,
            "is_qualifying": is_qualifying,
            "is_race": is_race,
            "quali_prefix": quali_prefix,
            "q1_size": q1_size,
            "q2_size": q2_size,
            "q3_size": q3_size,
            "strategy_summary": strategy_summary,
            "strategy_html": strategy_html,
            "plotly_js_cdn": PLOTLY_JS_CDN,
            "error": None,
        }

        if is_qualifying:
            prog_df, prog_summary = get_qualifying_progression(session_data, results)
            quali_prog_html = build_qualifying_progression_chart(
                prog_df,
                quali_prefix=quali_prefix,
                q2_size=q2_size,
                q3_size=q3_size,
            )
            quali_gap_charts = {}
            for seg in (1, 2, 3):
                cutoff_pos = q2_size if seg == 1 else (q3_size if seg == 2 else None)
                gap_df = get_qualifying_segment_gaps(results, seg)
                quali_gap_charts[seg] = build_qualifying_gap_chart(
                    gap_df,
                    f"{quali_prefix}{seg}",
                    cutoff_pos=cutoff_pos,
                )
            ctx["prog_summary"] = prog_summary
            ctx["quali_prog_html"] = quali_prog_html
            ctx["quali_gap_charts"] = quali_gap_charts
            ctx["pos_summary"] = {"leader": get_session_leader(session_data, results)}
        else:
            pace_df, pace_order, pace_summary = get_race_pace_data(session_data, stints_df)
            pace_html = build_race_pace_chart(pace_df, pace_order)
            pos_df, x_col, pos_summary = get_position_changes(session_data, positions_df, results)
            show_position_toggle = not pos_df.empty and pos_df["Driver"].nunique() > 10
            position_top10_html = (
                build_position_changes_chart(
                    pos_df,
                    x_col,
                    session_data,
                    base_order,
                    is_race=is_race,
                    max_drivers=10,
                )
                if show_position_toggle
                else None
            )
            position_html = build_position_changes_chart(pos_df, x_col, session_data, base_order, is_race=is_race)
            ctx["pace_summary"] = pace_summary
            ctx["pace_html"] = pace_html
            ctx["pos_summary"] = pos_summary
            ctx["show_position_toggle"] = show_position_toggle
            ctx["position_top10_html"] = position_top10_html
            ctx["position_html"] = position_html
    except (ValueError, RuntimeError) as exc:
        return render_template(
            "strategy.html",
            active_tab="strategy",
            selected=selected,
            error=str(exc),
        )

    return render_template("strategy.html", **ctx)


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