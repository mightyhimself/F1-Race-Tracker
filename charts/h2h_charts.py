import plotly.graph_objects as go

from charts.theme import apply_f1_theme, build_empty_figure
from config import H2H_DRIVER1_COLOR, H2H_DRIVER2_COLOR, TEXT_LIGHT

OUTLINE_COLOR = "#0D0D14"
TIE_LIMIT = 0.0005


def build_hover_text(segment, d1_code, d2_code):
    winner_code = d1_code if segment["winner"] == 1 else d2_code
    if segment["gain"] < TIE_LIMIT:
        faster_text = "Faster: Tied (0.000s)"
    else:
        faster_text = f"Faster: <b>{winner_code}</b> (-{segment['gain']:.3f}s)"

    lap_delta = segment["lap_delta"]
    if abs(lap_delta) < TIE_LIMIT:
        delta_text = "Level (0.000s)"
    elif lap_delta > 0:
        delta_text = f"{d1_code} ahead by {lap_delta:.3f}s"
    else:
        delta_text = f"{d2_code} ahead by {abs(lap_delta):.3f}s"

    lines = [
        f"<b>Micro-Sector #{segment['sector_num']}</b> ({segment['start_m']:,} – {segment['end_m']:,} m)",
        faster_text,
        f"Lap Delta: {delta_text}",
        f"Avg Speed: {d1_code} {segment['d1_avg_speed']} km/h vs. {d2_code} {segment['d2_avg_speed']} km/h",
        f"Avg Throttle: {d1_code} {segment['d1_avg_throttle']}% vs. {d2_code} {segment['d2_avg_throttle']}%",
        f"Braking: {d1_code} {segment['d1_brake_pct']}% vs. {d2_code} {segment['d2_brake_pct']}%",
        f"Min Gear: {d1_code} {segment['d1_min_gear']} vs. {d2_code} {segment['d2_min_gear']}",
    ]
    return "<br>".join(lines)


def add_track_outline(fig, segments):
    outline_x = []
    outline_y = []
    for segment in segments:
        outline_x.extend(segment["x"])
        outline_y.extend(segment["y"])

    fig.add_trace(
        go.Scatter(
            x=outline_x,
            y=outline_y,
            mode="lines",
            line={"color": OUTLINE_COLOR, "width": 15},
            hoverinfo="skip",
            showlegend=False,
        )
    )


def add_segment(fig, segment, d1_code, d2_code):
    color = H2H_DRIVER1_COLOR if segment["winner"] == 1 else H2H_DRIVER2_COLOR

    fig.add_trace(
        go.Scatter(
            x=segment["x"],
            y=segment["y"],
            mode="lines",
            line={"color": color, "width": 8.5},
            hoverinfo="text",
            text=build_hover_text(segment, d1_code, d2_code),
            hoverlabel={
                "bgcolor": "#151520",
                "bordercolor": color,
                "font": {"color": TEXT_LIGHT, "size": 12},
            },
            showlegend=False,
        )
    )


def add_legend_item(fig, driver_code, sectors_won, total_sectors, color):
    fig.add_trace(
        go.Scatter(
            x=[None],
            y=[None],
            mode="lines",
            name=f"{driver_code} faster ({sectors_won} / {total_sectors} sectors)",
            line={"color": color, "width": 6},
        )
    )


def add_start_finish(fig, x, y):
    fig.add_trace(
        go.Scatter(
            x=[x],
            y=[y],
            mode="markers+text",
            name="Start / Finish",
            marker={
                "color": "#FFFFFF",
                "size": 12,
                "symbol": "diamond",
                "line": {"color": OUTLINE_COLOR, "width": 2},
            },
            text=["S/F"],
            textposition="top center",
            textfont={"size": 11, "color": TEXT_LIGHT},
            hovertemplate="Start / Finish Line<extra></extra>",
        )
    )


def style_track_map(fig):
    apply_f1_theme(fig, height=680)
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False, scaleanchor="x", scaleratio=1)
    fig.update_layout(
        margin={"l": 20, "r": 20, "t": 48, "b": 20},
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.01,
            "xanchor": "center",
            "x": 0.5,
            "font": {"size": 13, "color": TEXT_LIGHT},
            "bgcolor": "rgba(0,0,0,0)",
        },
    )


def build_micro_sector_map(h2h_data):
    sectors = h2h_data.get("micro_sectors")
    if not sectors:
        return build_empty_figure("Track position data is not available for this lap.", height=540)

    d1_code = h2h_data["d1_code"]
    d2_code = h2h_data["d2_code"]
    segments = sectors["segments"]
    total_sectors = len(segments)

    fig = go.Figure()
    add_track_outline(fig, segments)
    for segment in segments:
        add_segment(fig, segment, d1_code, d2_code)

    add_legend_item(fig, d1_code, sectors["d1_sectors"], total_sectors, H2H_DRIVER1_COLOR)
    add_legend_item(fig, d2_code, sectors["d2_sectors"], total_sectors, H2H_DRIVER2_COLOR)
    add_start_finish(fig, sectors["start_x"], sectors["start_y"])
    style_track_map(fig)
    return fig
