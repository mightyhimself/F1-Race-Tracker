from dash import Dash, Input, Output, State, dcc, html

from charts.map_charts import build_race_map_figure
from charts.theme import build_empty_figure
from config import ACCENT_RED, RACE_MAP_DEFAULT_END_LAP, RACE_MAP_MAX_LAP_RANGE
from dash_apps import DASH_INDEX_STRING, make_kpi_card, parse_session_from_search
from data.loader import load_session
from data.race_map import get_race_map_data, get_race_map_metadata

ALL_DRIVERS_OPTION = {"label": "All Drivers (None)", "value": "ALL"}
SPEED_OPTIONS = [
    {"label": "1x (Real-time)", "value": 1},
    {"label": "2x", "value": 2},
    {"label": "4x", "value": 4},
    {"label": "8x", "value": 8},
]


def show_warning(message):
    return html.Div(message, className="alert alert-warning mb-3")


def make_graph(graph_id, figure):
    return dcc.Graph(
        id=graph_id,
        figure=figure,
        config={"responsive": True, "displayModeBar": "hover"},
    )


def build_driver_options(drivers):
    options = [ALL_DRIVERS_OPTION]
    for driver in drivers:
        label = driver["code"]
        if driver["team"]:
            label += f" ({driver['team']})"
        options.append({"label": label, "value": driver["code"]})
    return options


def build_laps_card(map_data):
    start_lap = map_data["start_lap"]
    end_lap = map_data["end_lap"]
    num_laps = end_lap - start_lap + 1
    lap_word = "lap" if num_laps == 1 else "laps"

    return make_kpi_card(
        title="Loaded Laps",
        value=f"Laps {start_lap} – {end_lap}",
        subtitle=f"{num_laps} {lap_word} of {map_data['total_laps']} total",
        subtitle_mono=True,
    )


def build_active_cars_card(map_data):
    counts = map_data["frame_active_counts"]
    lap_range = f"laps {map_data['start_lap']}–{map_data['end_lap']}"
    difference = counts[-1] - counts[0]
    car_word = "car" if abs(difference) == 1 else "cars"

    if difference < 0:
        value = f"{counts[0]} → {counts[-1]}"
        subtitle = f"{abs(difference)} {car_word} retired in {lap_range}"
    elif difference > 0:
        value = f"{counts[0]} → {counts[-1]}"
        subtitle = f"{difference} {car_word} joined in {lap_range}"
    elif min(counts) != max(counts):
        value = f"{min(counts)}–{max(counts)}"
        subtitle = "Active range across loaded laps"
    else:
        value = str(counts[0])
        subtitle = "Tracked on circuit"

    return make_kpi_card(title="Active Cars", value=value, subtitle=subtitle)


def build_speed_card(map_data, speed):
    num_frames = len(map_data["frame_labels"])
    return make_kpi_card(
        title="Playback Speed",
        value=f"{speed}x",
        subtitle=f"{num_frames} frames ({map_data['dt_step']}s step)",
        subtitle_mono=True,
    )


def build_highlight_card(map_data, highlight_driver):
    if highlight_driver == "ALL":
        value = "None"
        subtitle = "Showing all cars equally"
        color = "#A0A0B2"
    else:
        value = highlight_driver
        subtitle = "Emphasized on track"
        color = "#FFFFFF"
        for driver in map_data["drivers"]:
            if driver["code"] == highlight_driver:
                color = driver["color"]

    return make_kpi_card(
        title="Highlighted Driver",
        value=value,
        subtitle=subtitle,
        border_color=color,
        value_color=color,
    )


def build_kpi_row(map_data, speed, highlight_driver):
    cards = [
        build_laps_card(map_data),
        build_active_cars_card(map_data),
        build_speed_card(map_data, speed),
        build_highlight_card(map_data, highlight_driver),
    ]
    return html.Div(cards, className="row g-3 mb-4")


def make_dropdown(label, dropdown_id, column_class, options, value=None, placeholder=None):
    dropdown = dcc.Dropdown(
        id=dropdown_id,
        options=options,
        value=value,
        clearable=False,
        placeholder=placeholder,
        className="f1-dash-dropdown",
    )
    label_element = html.Label(label, className="console-label mb-2 d-block")
    return html.Div([label_element, dropdown], className=column_class)


def build_selection_card():
    load_button = html.Button(
        "Load Laps",
        id="rm-load-btn",
        n_clicks=0,
        className="btn btn-f1 w-100 fw-semibold py-2",
    )
    controls = [
        make_dropdown("From Lap", "rm-start-lap", "col-6 col-md-2", [], placeholder="Start"),
        make_dropdown("To Lap", "rm-end-lap", "col-6 col-md-2", [], placeholder="End"),
        make_dropdown("Speed", "rm-speed", "col-6 col-md-2", SPEED_OPTIONS, value=4),
        make_dropdown(
            "Highlight Driver", "rm-highlight", "col-6 col-md-4", [ALL_DRIVERS_OPTION], value="ALL"
        ),
        html.Div(load_button, className="col-12 col-md-2"),
    ]
    row = html.Div(controls, className="row g-3 align-items-end")
    card_body = html.Div(row, className="card-body p-3 p-md-4")
    return html.Div(card_body, className="card f1-card border-0 shadow-sm mb-4")


def build_map_header():
    title = html.H2("2D Circuit Replay", className="h5 fw-bold mb-1")
    description = html.P(
        "Synchronized car positions around the circuit across your chosen lap range.",
        className="small text-muted mb-0",
    )
    badge = html.Span(
        f"Max {RACE_MAP_MAX_LAP_RANGE} laps per load",
        className="badge text-bg-dark border border-secondary px-2 py-2 font-mono small",
    )
    return html.Div(
        [html.Div([title, description]), badge],
        className="d-flex flex-wrap align-items-start justify-content-between gap-2 mb-3",
    )


def build_map_guide():
    gold_ring = html.Strong("Gold ring", style={"color": "#FFD700"})
    white_ring = html.Strong("White ring", className="text-light")

    return html.Div(
        [
            html.Span("How to read:", className="console-label text-f1-red me-1"),
            html.Span("Official team colors"),
            html.Span("·", className="text-muted"),
            html.Span([gold_ring, " = Race Leader (P1)"]),
            html.Span("·", className="text-muted"),
            html.Span([white_ring, " = 2nd car of team"]),
            html.Span("·", className="text-muted"),
            html.Span("Use Play/Pause or drag the slider below the map"),
        ],
        className="chart-guide d-flex flex-wrap align-items-center gap-3 px-3 py-2 rounded-2 mb-3 small",
    )


def build_map_card():
    loading_figure = build_empty_figure("Loading race positions...", height=620)
    graph_container = html.Div(make_graph("rm-map-graph", loading_figure), id="rm-graph-container")
    card_body = html.Div(
        [build_map_header(), build_map_guide(), graph_container],
        className="card-body p-4",
    )
    return html.Div(card_body, className="card f1-card border-0 shadow-sm")


def build_layout():
    results = dcc.Loading(
        [html.Div(id="rm-kpi-row"), build_map_card()],
        type="circle",
        color=ACCENT_RED,
    )

    return html.Div(
        [
            dcc.Location(id="rm-url", refresh=False),
            build_selection_card(),
            html.Div(id="rm-status"),
            results,
        ],
        className="container-fluid px-0 pb-3",
    )


def register_race_map_app(flask_app):
    dash_app = Dash(
        __name__,
        server=flask_app,
        url_base_pathname="/dash/race-map/",
        title="2D Race Map",
        external_stylesheets=[
            "https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css",
            "https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;600&family=Titillium+Web:wght@400;600;700;900&display=swap",
            "/static/css/style.css",
        ],
    )
    dash_app.index_string = DASH_INDEX_STRING
    dash_app.layout = build_layout()

    @dash_app.callback(
        Output("rm-start-lap", "options"),
        Output("rm-start-lap", "value"),
        Output("rm-end-lap", "options"),
        Output("rm-end-lap", "value"),
        Output("rm-highlight", "options"),
        Output("rm-highlight", "value"),
        Input("rm-url", "search"),
    )
    def populate_controls(search):
        selected = parse_session_from_search(search)
        if selected is None:
            return [], None, [], None, [ALL_DRIVERS_OPTION], "ALL"

        year, gp_name, session_code = selected
        try:
            session = load_session(year, gp_name, session_code)
            metadata = get_race_map_metadata(session)
        except Exception:
            return [], None, [], None, [ALL_DRIVERS_OPTION], "ALL"

        total_laps = metadata["total_laps"]
        lap_options = [{"label": f"Lap {lap}", "value": lap} for lap in range(1, total_laps + 1)]
        driver_options = build_driver_options(metadata["drivers"])

        start_lap = None
        end_lap = None
        if total_laps > 0:
            start_lap = 1
            end_lap = min(RACE_MAP_DEFAULT_END_LAP, total_laps)

        return lap_options, start_lap, lap_options, end_lap, driver_options, "ALL"

    @dash_app.callback(
        Output("rm-status", "children"),
        Output("rm-kpi-row", "children"),
        Output("rm-graph-container", "children"),
        Input("rm-url", "search"),
        Input("rm-load-btn", "n_clicks"),
        Input("rm-speed", "value"),
        Input("rm-highlight", "value"),
        State("rm-start-lap", "value"),
        State("rm-end-lap", "value"),
    )
    def update_race_map(search, n_clicks, speed, highlight_driver, start_lap, end_lap):
        selected = parse_session_from_search(search)
        if selected is None:
            message = "Please select a Season, Grand Prix, and Race/Sprint session first."
            empty_map = build_empty_figure(message, height=620)
            return show_warning(message), html.Div(), make_graph("rm-map-graph-empty", empty_map)

        year, gp_name, session_code = selected
        try:
            session = load_session(year, gp_name, session_code)
            if start_lap is None or end_lap is None:
                start_lap = 1
                end_lap = min(RACE_MAP_DEFAULT_END_LAP, get_race_map_metadata(session)["total_laps"])
            map_data = get_race_map_data(session, start_lap, end_lap, speed_multiplier=speed)
        except Exception as error:
            empty_map = build_empty_figure("Adjust the lap range and click Load Laps.", height=620)
            return show_warning(str(error)), html.Div(), make_graph("rm-map-graph-error", empty_map)

        kpi_row = build_kpi_row(map_data, speed, highlight_driver)
        figure = build_race_map_figure(
            map_data, speed_multiplier=speed, highlight_driver=highlight_driver
        )
        graph_id = f"rm-graph-{start_lap}-{end_lap}-{speed}-{highlight_driver}"
        return html.Div(), kpi_row, make_graph(graph_id, figure)

    return dash_app
