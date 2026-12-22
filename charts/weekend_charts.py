import pandas as pd
import plotly.graph_objects as go

from charts.theme import apply_f1_theme, figure_to_html
from config import TEXT_LIGHT


def build_top_speeds_chart(df):
    if df is None or df.empty:
        return None

    x_min = max(0, int(df["SpeedST"].min()) - 12)
    x_max = int(df["SpeedST"].max()) + 14

    hover_rows = []
    for _, row in df.iterrows():
        if pd.notna(row["LapNumber"]):
            lap_str = f"Lap {int(row['LapNumber'])}"
        else:
            lap_str = "Lap N/A"
        team = row["Team"] or "Unknown team"
        hover_rows.append(
            f"<b>{row['Driver']}</b> ({team})<br>"
            f"Top speed: {row['SpeedST']:.0f} km/h ({lap_str})"
        )

    fig = go.Figure(
        data=[
            go.Bar(
                y=df["Driver"],
                x=df["SpeedST"],
                orientation="h",
                marker={"color": df["Color"], "line": {"width": 0}},
                text=[f"{v:.0f} km/h" for v in df["SpeedST"]],
                textposition="outside",
                textfont={"color": TEXT_LIGHT, "size": 12},
                hovertext=hover_rows,
                hovertemplate="%{hovertext}<extra></extra>",
            )
        ]
    )

    height = max(380, 28 * len(df) + 80)
    apply_f1_theme(fig, height=height)
    fig.update_layout(
        showlegend=False,
        margin={"l": 55, "r": 70, "t": 20, "b": 45},
        yaxis={"autorange": "reversed", "tickfont": {"size": 12}},
        xaxis={"title": "Speed trap (km/h)", "range": [x_min, x_max]},
    )
    return figure_to_html(fig)
