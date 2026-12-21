import plotly.graph_objects as go

from config import BG_CARD, GRID_COLOR, TEXT_LIGHT, TEXT_MUTED

COMPOUND_COLORS = {
    "SOFT": "#DA291C",
    "MEDIUM": "#FFD12E",
    "HARD": "#F0F0EC",
    "INTERMEDIATE": "#43B02A",
    "WET": "#0067AD",
    "UNKNOWN": "#888888",
    "TEST_UNKNOWN": "#888888",
}


def apply_f1_theme(fig, title=None, height=None):
    layout_updates = {
        "template": "plotly_dark",
        "paper_bgcolor": BG_CARD,
        "plot_bgcolor": BG_CARD,
        "font": {"color": TEXT_LIGHT, "family": "system-ui, -apple-system, sans-serif"},
        "xaxis": {"gridcolor": GRID_COLOR, "zerolinecolor": GRID_COLOR},
        "yaxis": {"gridcolor": GRID_COLOR, "zerolinecolor": GRID_COLOR},
        "margin": {"l": 50, "r": 30, "t": 55 if title else 30, "b": 45},
    }
    if title is not None:
        layout_updates["title"] = {"text": title, "x": 0.02, "font": {"size": 16}}
    if height is not None:
        layout_updates["height"] = height

    fig.update_layout(**layout_updates)
    return fig


def figure_to_html(fig):
    return fig.to_html(
        full_html=False,
        include_plotlyjs=False,
        config={"responsive": True, "displayModeBar": "hover"},
    )


def build_empty_figure(message, height=540):
    fig = go.Figure()
    apply_f1_theme(fig, height=height)
    fig.update_layout(
        xaxis={"visible": False},
        yaxis={"visible": False},
        margin={"l": 20, "r": 20, "t": 20, "b": 20},
        annotations=[
            {
                "text": message,
                "xref": "paper",
                "yref": "paper",
                "x": 0.5,
                "y": 0.5,
                "showarrow": False,
                "font": {"size": 14, "color": TEXT_MUTED},
            }
        ],
    )
    return fig


def get_driver_color(driver_code, session):
    key = str(driver_code).upper().strip()
    return session.driver_colors.get(key, "#FFFFFF")


def get_compound_color(compound):
    key = str(compound).upper().strip()
    return COMPOUND_COLORS.get(key, "#AAAAAA")
