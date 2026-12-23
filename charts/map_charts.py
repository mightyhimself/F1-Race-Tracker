import plotly.graph_objects as go

from charts.theme import apply_f1_theme
from config import ACCENT_RED, BG_CARD, TEXT_LIGHT

OUTLINE_COLOR = "#0D0D14"
TRACK_COLOR = "#3A3A52"
WHITE = "#FFFFFF"
GOLD = "#FFD700"
FONT = "JetBrains Mono, monospace"
SLIDER_START = 0.16
SLIDER_LENGTH = 0.84


def get_driver_style(driver, highlight_driver):
    is_second_car = driver["is_second_car"]
    style = {
        "code": driver["code"],
        "color": driver["color"],
        "hover": f"<b>{driver['code']}</b><br>{driver['team'] or 'Unknown Team'}",
        "size": 13,
        "opacity": 1.0,
        "line_color": WHITE if is_second_car else OUTLINE_COLOR,
        "line_width": 2.2 if is_second_car else 1.5,
        "text_color": TEXT_LIGHT,
    }

    if highlight_driver == driver["code"]:
        style["size"] = 18
        style["line_color"] = WHITE
        style["line_width"] = 3.0
        style["text_color"] = WHITE
    elif highlight_driver != "ALL":
        style["size"] = 10
        style["opacity"] = 0.42
        style["line_width"] = 1.8 if is_second_car else 1.2
        style["text_color"] = "#9B9BB0"

    return style


def get_visible_cars(styles, visible):
    labels = []
    sizes = []
    opacities = []
    for style, is_visible in zip(styles, visible):
        labels.append(style["code"] if is_visible else "")
        sizes.append(style["size"] if is_visible else 0)
        opacities.append(style["opacity"] if is_visible else 0)
    return labels, sizes, opacities


def build_hud_text(map_data, frame):
    parts = [
        f"<b>LAP {map_data['frame_laps'][frame]} / {map_data['total_laps']}</b>",
        f"<span style='color:{GOLD}'>P1: {map_data['leader_codes'][frame]}</span>",
        f"<span style='color:#E5E7EB'>P2: {map_data['p2_codes'][frame]}</span>",
        f"<span style='color:#F59E0B'>P3: {map_data['p3_codes'][frame]}</span>",
        f"<span style='color:#A0A0B2'>Active: {map_data['frame_active_counts'][frame]}</span>",
    ]
    return "   ·   ".join(parts)


def add_track(fig, track):
    for color, width in ((OUTLINE_COLOR, 15), (TRACK_COLOR, 7)):
        fig.add_trace(
            go.Scatter(
                x=track["x"],
                y=track["y"],
                mode="lines",
                line={"color": color, "width": width},
                hoverinfo="skip",
                showlegend=False,
            )
        )


def add_start_finish(fig, track):
    fig.add_trace(
        go.Scatter(
            x=[track["start_x"]],
            y=[track["start_y"]],
            mode="markers+text",
            marker={
                "color": WHITE,
                "size": 12,
                "symbol": "diamond",
                "line": {"color": OUTLINE_COLOR, "width": 2},
            },
            text=["S/F"],
            textposition="bottom center",
            textfont={"size": 10, "color": TEXT_LIGHT},
            hovertemplate="Start / Finish Line<extra></extra>",
            showlegend=False,
        )
    )


def add_cars(fig, map_data, styles):
    labels, sizes, opacities = get_visible_cars(styles, map_data["frames_visible"][0])

    fig.add_trace(
        go.Scatter(
            x=map_data["frames_x"][0],
            y=map_data["frames_y"][0],
            ids=[style["code"] for style in styles],
            mode="markers+text",
            text=labels,
            textposition="top center",
            textfont={
                "size": 10,
                "color": [style["text_color"] for style in styles],
                "family": FONT,
            },
            marker={
                "size": sizes,
                "color": [style["color"] for style in styles],
                "opacity": opacities,
                "line": {
                    "color": [style["line_color"] for style in styles],
                    "width": [style["line_width"] for style in styles],
                },
            },
            hovertext=[style["hover"] for style in styles],
            hovertemplate="%{hovertext}<extra></extra>",
            showlegend=False,
        )
    )


def add_leader_ring(fig, map_data):
    fig.add_trace(
        go.Scatter(
            x=[map_data["leader_x"][0]],
            y=[map_data["leader_y"][0]],
            mode="markers",
            marker={
                "symbol": "circle-open",
                "size": 22,
                "color": GOLD,
                "line": {"color": GOLD, "width": 3.2},
            },
            hoverinfo="skip",
            showlegend=False,
        )
    )


def add_hud(fig, map_data):
    fig.add_trace(
        go.Scatter(
            x=[map_data["bounds"]["hud_x"]],
            y=[map_data["bounds"]["hud_y"]],
            mode="text",
            text=[build_hud_text(map_data, 0)],
            textposition="middle center",
            textfont={"size": 18, "color": TEXT_LIGHT, "family": FONT},
            hoverinfo="skip",
            showlegend=False,
        )
    )


def build_frame(map_data, styles, frame):
    labels, sizes, opacities = get_visible_cars(styles, map_data["frames_visible"][frame])
    cars = go.Scatter(
        x=map_data["frames_x"][frame],
        y=map_data["frames_y"][frame],
        ids=[style["code"] for style in styles],
        text=labels,
        marker={"size": sizes, "opacity": opacities},
    )
    leader_ring = go.Scatter(x=[map_data["leader_x"][frame]], y=[map_data["leader_y"][frame]])
    hud = go.Scatter(text=[build_hud_text(map_data, frame)])

    return go.Frame(
        name=map_data["frame_labels"][frame],
        data=[cars, leader_ring, hud],
        traces=[3, 4, 5],
    )


def get_animation_options(frame_duration=0, transition=None):
    return {
        "frame": {"duration": frame_duration, "redraw": False},
        "mode": "immediate",
        "transition": transition or {"duration": 0},
    }


def build_play_buttons(time_step, speed):
    frame_duration = round(time_step * 1000 / speed)
    play_options = get_animation_options(
        frame_duration, {"duration": frame_duration - 20, "easing": "linear"}
    )
    play_options["fromcurrent"] = True

    return {
        "type": "buttons",
        "direction": "left",
        "showactive": False,
        "x": 0.0,
        "y": -0.04,
        "xanchor": "left",
        "yanchor": "top",
        "pad": {"r": 10, "t": 12},
        "bgcolor": "#232334",
        "bordercolor": TRACK_COLOR,
        "font": {"color": TEXT_LIGHT, "size": 12},
        "buttons": [
            {
                "label": f"▶ Play ({speed}x)",
                "method": "animate",
                "args": [None, play_options],
            },
            {
                "label": "⏸ Pause",
                "method": "animate",
                "args": [[None], get_animation_options()],
            },
        ],
    }


def build_slider(frame_labels):
    steps = []
    for label in frame_labels:
        steps.append(
            {
                "label": label,
                "method": "animate",
                "args": [[label], get_animation_options()],
            }
        )

    return {
        "active": 0,
        "x": SLIDER_START,
        "len": SLIDER_LENGTH,
        "y": -0.03,
        "xanchor": "left",
        "yanchor": "top",
        "pad": {"t": 10, "b": 8},
        "bgcolor": BG_CARD,
        "bordercolor": TRACK_COLOR,
        "activebgcolor": ACCENT_RED,
        "tickcolor": "#55556E",
        "ticklen": 0,
        "minorticklen": 0,
        "font": {"color": "rgba(0,0,0,0)", "size": 1},
        "currentvalue": {
            "prefix": "Current: ",
            "visible": True,
            "offset": 8,
            "xanchor": "left",
            "font": {"size": 13, "color": TEXT_LIGHT},
        },
        "steps": steps,
    }


def build_lap_markers(frame_laps):
    markers = []
    last_frame = max(1, len(frame_laps) - 1)
    previous_lap = None

    for frame, lap in enumerate(frame_laps):
        if lap != previous_lap:
            progress = frame / last_frame
            markers.append(
                {
                    "x": SLIDER_START + 0.008 + (SLIDER_LENGTH - 0.016) * progress,
                    "y": -0.116,
                    "xref": "paper",
                    "yref": "paper",
                    "xanchor": "right" if progress > 0.96 else "center",
                    "yanchor": "top",
                    "text": f"<span style='color:{ACCENT_RED}'>│</span><br>Lap {lap}",
                    "showarrow": False,
                    "font": {"size": 10, "color": TEXT_LIGHT, "family": FONT},
                }
            )
        previous_lap = lap

    return markers


def style_race_map(fig, bounds):
    apply_f1_theme(fig, height=800)
    fig.update_layout(margin={"l": 16, "r": 16, "t": 12, "b": 122})
    fig.update_xaxes(
        visible=False,
        range=[bounds["x_min"], bounds["x_max"]],
        autorange=False,
    )
    fig.update_yaxes(
        visible=False,
        range=[bounds["y_min"], bounds["y_max"]],
        autorange=False,
        scaleanchor="x",
        scaleratio=1,
    )


def build_race_map_figure(map_data, speed_multiplier=4, highlight_driver="ALL"):
    styles = [get_driver_style(driver, highlight_driver) for driver in map_data["drivers"]]
    frame_labels = map_data["frame_labels"]

    fig = go.Figure()
    add_track(fig, map_data["track"])
    add_start_finish(fig, map_data["track"])
    add_cars(fig, map_data, styles)
    add_leader_ring(fig, map_data)
    add_hud(fig, map_data)
    fig.frames = [build_frame(map_data, styles, frame) for frame in range(len(frame_labels))]

    style_race_map(fig, map_data["bounds"])
    fig.update_layout(
        annotations=build_lap_markers(map_data["frame_laps"]),
        updatemenus=[build_play_buttons(map_data["dt_step"], speed_multiplier)],
        sliders=[build_slider(frame_labels)],
    )
    return fig
