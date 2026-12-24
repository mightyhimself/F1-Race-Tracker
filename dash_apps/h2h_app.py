from dash import Dash, Input, Output, State, dcc, html, no_update

from charts.h2h_charts import build_micro_sector_map
from charts.theme import build_empty_figure
from config import H2H_DRIVER1_COLOR, H2H_DRIVER2_COLOR
from dash_apps import (
    DASH_INDEX_STRING,
    STYLESHEETS,
    make_kpi_card,
    parse_session_from_search,
    show_warning,
)
from data.head_to_head import NUM_SECTORS, get_drivers_and_laps, get_head_to_head_data
from data.loader import load_session


def build_driver_options(drivers):
    options = []
    for position, driver in enumerate(drivers, start=1):
        label = f"P{position} · {driver['code']} — {driver['fastest_lap_str']}"
        if driver["team"]:
            label += f" ({driver['team']})"
        options.append({"label": label, "value": driver["code"]})
    return options


def build_lap_options(driver):
    best_lap = driver["fastest_lap_num"]
    best_time = driver["fastest_lap_str"]
    options = [{"label": f"Fastest Lap ({best_time} · Lap {best_lap})", "value": "fastest"}]

    for lap in driver["laps"]:
        lap_num = lap["lap_number"]
        label = f"Lap {lap_num} — {lap['lap_time_str']}"
        if lap_num == best_lap:
            label += " (Best)"
        options.append({"label": label, "value": str(lap_num)})

    return options


def get_driver_lap_options(driver_code, search):
    selected = parse_session_from_search(search)
    if selected is None or not driver_code:
        return [], "fastest"

    year, gp_name, session_code = selected
    try:
        session = load_session(year, gp_name, session_code)
        catalog = get_drivers_and_laps(session)
    except Exception:
        return [], "fastest"

    driver = catalog["by_code"].get(driver_code)
    if not driver:
        return [], "fastest"

    return build_lap_options(driver), "fastest"


def build_kpi_row(h2h_data):
    d1 = h2h_data["d1_code"]
    d2 = h2h_data["d2_code"]
    gap = h2h_data["gap_str"]
    track_length = h2h_data["track_length_m"]

    if h2h_data["faster_driver"] == 1:
        gap_value = f"{d1} -{gap}"
        gap_subtitle = f"Faster than {d2} over {track_length} m"
        gap_color = H2H_DRIVER1_COLOR
    elif h2h_data["faster_driver"] == 2:
        gap_value = f"{d2} -{gap}"
        gap_subtitle = f"Faster than {d1} over {track_length} m"
        gap_color = H2H_DRIVER2_COLOR
    else:
        gap_value = "0.000s"
        gap_subtitle = "Identical lap times"
        gap_color = "#FFFFFF"

    drivers_label = f"{d1} vs. {d2}"
    top_speeds = f"{h2h_data['d1_top_speed']} / {h2h_data['d2_top_speed']}"
    sectors = h2h_data.get("micro_sectors")
    if sectors:
        sectors_title = "Micro-Sectors Won"
        sectors_value = f"{sectors['d1_sectors']} – {sectors['d2_sectors']}"
        sectors_subtitle = f"{drivers_label} · Top speed {top_speeds} km/h"
    else:
        sectors_title = "Top Speeds"
        sectors_value = top_speeds
        sectors_subtitle = f"Top speed (km/h) · {drivers_label}"

    cards = [
        make_kpi_card(
            title=f"{d1} · Lap {h2h_data['d1_lap_num']}",
            value=h2h_data["d1_lap_str"],
            subtitle=h2h_data["d1_team"] or "Driver 1",
            dot_color=H2H_DRIVER1_COLOR,
            border_color=H2H_DRIVER1_COLOR,
        ),
        make_kpi_card(
            title=f"{d2} · Lap {h2h_data['d2_lap_num']}",
            value=h2h_data["d2_lap_str"],
            subtitle=h2h_data["d2_team"] or "Driver 2",
            dot_color=H2H_DRIVER2_COLOR,
            border_color=H2H_DRIVER2_COLOR,
        ),
        make_kpi_card(
            title="Lap Time Gap",
            value=gap_value,
            subtitle=gap_subtitle,
            border_color=gap_color,
            value_color=gap_color,
        ),
        make_kpi_card(
            title=sectors_title,
            value=sectors_value,
            subtitle=sectors_subtitle,
            subtitle_mono=True,
        ),
    ]
    return html.Div(cards, className="row g-3 mb-4")


def make_dropdown(label, dropdown_id, placeholder, value=None, dot_color=None):
    if dot_color:
        dot = html.Span(className="team-dot", style={"backgroundColor": dot_color})
        label_el = html.Label([dot, label], className="console-label mb-2 d-flex align-items-center gap-2")
    else:
        label_el = html.Label(label, className="console-label mb-2 d-block")

    dropdown = dcc.Dropdown(
        id=dropdown_id,
        options=[],
        value=value,
        clearable=False,
        placeholder=placeholder,
        className="f1-dash-dropdown",
    )
    return html.Div([label_el, dropdown], className="col-md-3")


def build_layout():
    selection_card = html.Div(
        html.Div(
            html.Div(
                [
                    make_dropdown("Driver 1", "h2h-driver1", "Select Driver 1", dot_color=H2H_DRIVER1_COLOR),
                    make_dropdown("Lap (Driver 1)", "h2h-lap1", "Select lap", value="fastest"),
                    make_dropdown("Driver 2", "h2h-driver2", "Select Driver 2", dot_color=H2H_DRIVER2_COLOR),
                    make_dropdown("Lap (Driver 2)", "h2h-lap2", "Select lap", value="fastest"),
                ],
                className="row g-3 align-items-end",
            ),
            className="card-body p-3 p-md-4",
        ),
        className="card f1-card border-0 shadow-sm mb-4",
    )

    map_header = html.Div(
        [
            html.Div(
                [
                    html.H2("Micro-Sector Track Dominance", className="h5 fw-bold mb-1"),
                    html.P(
                        f"Circuit divided into {NUM_SECTORS} equal distance segments, "
                        "colored by whichever driver was faster through each segment.",
                        className="small text-muted mb-0",
                    ),
                ]
            ),
            html.Div(id="h2h-track-badges", className="d-flex flex-wrap gap-2 font-mono small"),
        ],
        className="d-flex flex-wrap align-items-start justify-content-between gap-2 mb-3",
    )

    map_guide = html.Div(
        [
            html.Span("How to read:", className="console-label text-f1-red me-1"),
            html.Span([
                html.Span(className="team-dot me-1", style={"backgroundColor": H2H_DRIVER1_COLOR}),
                html.Strong("Red", className="text-light"),
                " = Driver 1",
            ]),
            html.Span("·", className="text-muted"),
            html.Span([
                html.Span(className="team-dot me-1", style={"backgroundColor": H2H_DRIVER2_COLOR}),
                html.Strong("Blue", className="text-light"),
                " = Driver 2",
            ]),
            html.Span("·", className="text-muted"),
            html.Span("Hover any segment for Delta, Speed, Throttle, Braking, and Min Gear"),
        ],
        className="chart-guide d-flex flex-wrap align-items-center gap-3 px-3 py-2 rounded-2 mb-3 small",
    )

    map_graph = dcc.Graph(
        id="h2h-map-graph",
        figure=build_empty_figure("Select two drivers to compare their laps.", height=540),
        config={"responsive": True, "displayModeBar": "hover"},
    )
    map_card = html.Div(
        html.Div([map_header, map_guide, map_graph], className="card-body p-4"),
        className="card f1-card border-0 shadow-sm",
    )

    results = dcc.Loading(
        [html.Div(id="h2h-kpi-row"), map_card],
        type="circle",
        color=H2H_DRIVER1_COLOR,
    )

    return html.Div(
        [
            dcc.Location(id="h2h-url", refresh=False),
            selection_card,
            html.Div(id="h2h-load-error"),
            html.Div(id="h2h-status"),
            results,
        ],
        className="container-fluid px-0 pb-3",
    )


def register_h2h_app(flask_app):
    dash_app = Dash(
        __name__,
        server=flask_app,
        url_base_pathname="/dash/h2h/",
        title="Head-to-Head Comparisons",
        external_stylesheets=STYLESHEETS,
    )
    dash_app.index_string = DASH_INDEX_STRING
    dash_app.layout = build_layout()

    @dash_app.callback(
        Output("h2h-driver1", "options"),
        Output("h2h-driver1", "value"),
        Output("h2h-driver2", "options"),
        Output("h2h-driver2", "value"),
        Output("h2h-load-error", "children"),
        Input("h2h-url", "search"),
    )
    def populate_drivers(search):
        selected = parse_session_from_search(search)
        if selected is None:
            return [], None, [], None, html.Div()

        year, gp_name, session_code = selected
        try:
            session = load_session(year, gp_name, session_code)
            drivers = get_drivers_and_laps(session)["drivers"]
        except Exception as error:
            warning = show_warning(f"Could not load drivers for this session: {error}")
            return [], None, [], None, warning

        if not drivers:
            warning = show_warning("No timed laps were found for this session.")
            return [], None, [], None, warning

        options = build_driver_options(drivers)
        driver1 = drivers[0]["code"]
        driver2 = drivers[1]["code"] if len(drivers) > 1 else driver1
        return options, driver1, options, driver2, html.Div()

    @dash_app.callback(
        Output("h2h-lap1", "options"),
        Output("h2h-lap1", "value"),
        Input("h2h-driver1", "value"),
        State("h2h-url", "search"),
    )
    def populate_lap1_options(driver_code, search):
        return get_driver_lap_options(driver_code, search)

    @dash_app.callback(
        Output("h2h-lap2", "options"),
        Output("h2h-lap2", "value"),
        Input("h2h-driver2", "value"),
        State("h2h-url", "search"),
    )
    def populate_lap2_options(driver_code, search):
        return get_driver_lap_options(driver_code, search)

    @dash_app.callback(
        Output("h2h-status", "children"),
        Output("h2h-kpi-row", "children"),
        Output("h2h-track-badges", "children"),
        Output("h2h-map-graph", "figure"),
        Input("h2h-lap1", "value"),
        Input("h2h-lap2", "value"),
        State("h2h-driver1", "value"),
        State("h2h-driver2", "value"),
        State("h2h-url", "search"),
    )
    def update_comparison(lap1, lap2, driver1, driver2, search):
        selected = parse_session_from_search(search)
        if selected is None:
            message = "Please select a Season, Grand Prix, and Session first."
            return show_warning(message), html.Div(), [], build_empty_figure(message)

        if not driver1 or not driver2:
            return no_update, no_update, no_update, no_update

        year, gp_name, session_code = selected
        try:
            session = load_session(year, gp_name, session_code)
            h2h_data = get_head_to_head_data(session, driver1, lap1, driver2, lap2)
        except Exception as error:
            warning = show_warning(f"Could not compare the selected laps: {error}")
            empty_map = build_empty_figure("Try selecting a different driver or lap number.")
            return warning, html.Div(), [], empty_map

        track_length = h2h_data["track_length_m"]
        sector_length = round(track_length / NUM_SECTORS)
        badge_class = "badge text-bg-dark border border-secondary px-2 py-2"
        track_badges = [
            html.Span(f"Track Length: {track_length:,} m ({track_length / 1000:.2f} km)", className=badge_class),
            html.Span(f"Sector Length: ~{sector_length:,} m", className=badge_class),
        ]

        return html.Div(), build_kpi_row(h2h_data), track_badges, build_micro_sector_map(h2h_data)

    return dash_app
