import pandas as pd
import plotly.graph_objects as go

from charts.theme import apply_f1_theme, figure_to_html, get_compound_color
from data.weekend_stats import format_lap_time

COMPOUND_ORDER = ["SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET", "UNKNOWN"]
LIGHT_COMPOUNDS = {"MEDIUM", "HARD"}
MONO = "JetBrains Mono, monospace"
MONO_TICKS = {"family": MONO, "size": 11}
TOP_LEGEND = {
    "orientation": "h",
    "yanchor": "bottom",
    "y": 1.02,
    "xanchor": "left",
    "x": 0,
    "font": {"size": 12, "family": MONO},
}
CYAN = "#00E5FF"


def add_cutoff_line(fig, text, text_pos, y=None, x=None):
    line = {"color": "rgba(0, 229, 255, 0.85)", "width": 1.6, "dash": "dash"}
    font = {"color": CYAN, "size": 10.5, "family": MONO}
    if y is not None:
        fig.add_hline(y=y, line=line, annotation_text=text, annotation_position=text_pos, annotation_font=font)
    else:
        fig.add_vline(x=x, line=line, annotation_text=text, annotation_position=text_pos, annotation_font=font)


def add_compound_stint_bar(fig, subset, compound, seg_line):
    text_color = "#111118" if compound in LIGHT_COMPOUNDS else "#FFFFFF"
    labels = [f"{length}L" for length in subset["StintLength"]]
    customdata = list(
        zip(subset["LapStart"], subset["LapEnd"], subset["StintNumber"], subset["Team"], subset["Segment"])
    )
    hovertemplate = (
        "<b>%{y}</b> (%{customdata[3]})<br>"
        f"Compound: <b>{compound.title()}</b><br>"
        f"{seg_line}"
        "Stint %{customdata[2]}: Laps %{customdata[0]}–%{customdata[1]} "
        "(<b>%{x} laps</b>)<extra></extra>"
    )
    fig.add_trace(
        go.Bar(
            name=compound.title(),
            y=subset["Driver"],
            x=subset["StintLength"],
            base=subset["LapStart"] - 1,
            orientation="h",
            marker={"color": get_compound_color(compound), "line": {"color": "#111118", "width": 1.6}},
            text=labels,
            textposition="inside",
            insidetextanchor="middle",
            textfont={"size": 10, "color": text_color, "family": MONO},
            customdata=customdata,
            hovertemplate=hovertemplate,
        )
    )


def build_tyre_strategy_chart(stints_df, driver_order, quali_prefix=None, q2_size=15, q3_size=10):
    if stints_df is None or stints_df.empty or not driver_order:
        return None

    fig = go.Figure()
    present_compounds = set(stints_df["Compound"])
    ordered_compounds = [c for c in COMPOUND_ORDER if c in present_compounds]
    for compound in sorted(present_compounds):
        if compound not in ordered_compounds:
            ordered_compounds.append(compound)

    seg_line = "Segment: <b>%{customdata[4]}</b><br>" if quali_prefix else ""
    for compound in ordered_compounds:
        add_compound_stint_bar(fig, stints_df[stints_df["Compound"] == compound], compound, seg_line)

    max_lap = stints_df["LapEnd"].max()
    apply_f1_theme(fig, height=max(460, len(driver_order) * 26 + 90))
    fig.update_layout(
        barmode="overlay",
        margin={"l": 56, "r": 24, "t": 44, "b": 48},
        xaxis_title="Lap Number",
        yaxis_title="",
        legend=TOP_LEGEND,
    )
    fig.update_xaxes(range=[0, max_lap + 1])
    fig.update_yaxes(
        categoryorder="array",
        categoryarray=driver_order,
        autorange="reversed",
        tickfont=MONO_TICKS,
    )

    if quali_prefix:
        if len(driver_order) > q3_size:
            add_cutoff_line(fig, f"▼ Eliminated in {quali_prefix}2 (P{q3_size + 1}–P{q2_size})", "bottom right", y=q3_size - 0.5)
        if len(driver_order) > q2_size:
            add_cutoff_line(fig, f"▼ Eliminated in {quali_prefix}1 (P{q2_size + 1}+)", "bottom right", y=q2_size - 0.5)

    return figure_to_html(fig)


def format_axis_laptime(seconds, show_tenths=False):
    if show_tenths:
        total_tenths = int(round(seconds * 10))
        minutes = total_tenths // 600
        rem_tenths = total_tenths % 600
        secs = rem_tenths // 10
        tenths = rem_tenths % 10
        return f"{minutes}:{secs:02d}.{tenths}"
    total_secs = int(round(seconds))
    minutes = total_secs // 60
    secs = total_secs % 60
    return f"{minutes}:{secs:02d}"


def build_laptime_ticks(y_min, y_max):
    span = max(0.5, y_max - y_min)
    step = 10.0
    for candidate in (0.5, 1.0, 2.0, 5.0, 10.0):
        if span / candidate <= 9:
            step = candidate
            break

    show_tenths = step < 1.0
    start_idx = int(y_min // step)
    end_idx = int(y_max // step)
    if end_idx * step < y_max:
        end_idx += 1

    tickvals = []
    ticktext = []
    for idx in range(start_idx, end_idx + 1):
        val = round(idx * step, 3)
        tickvals.append(val)
        ticktext.append(format_axis_laptime(val, show_tenths=show_tenths))

    return tickvals, ticktext


def build_pace_box_tooltip(driver, times):
    min_t = times.min()
    q1_t = times.quantile(0.25)
    med_t = times.median()
    q3_t = times.quantile(0.75)
    max_t = times.max()
    lap_count = len(times)
    lap_word = "lap" if lap_count == 1 else "laps"
    summary_text = (
        f"<b>{driver}</b> ({lap_count} clean {lap_word})<br>"
        f"Fastest Lap: <b>{format_lap_time(min_t)}</b><br>"
        f"Median Pace: <b>{format_lap_time(med_t)}</b><br>"
        f"Typical Range: <b>{format_lap_time(q1_t)} – {format_lap_time(q3_t)}</b><br>"
        f"Slowest Clean Lap: <b>{format_lap_time(max_t)}</b><br>"
        f"Consistency Spread: <b>{q3_t - q1_t:.3f}s</b>"
    )
    return q1_t, med_t, q3_t, summary_text


def add_driver_pace_traces(fig, driver, drv_df):
    color = drv_df["Color"].iloc[0]
    lap_nums = drv_df["LapNumber"].fillna(0).astype(int)
    customdata = list(zip(drv_df["LapTimeStr"], lap_nums, drv_df["Compound"]))
    fig.add_trace(
        go.Box(
            x=drv_df["Driver"],
            y=drv_df["LapTime"],
            name=driver,
            marker={"color": color, "size": 4},
            line={"color": color, "width": 1.7},
            boxpoints="outliers",
            hoveron="points",
            customdata=customdata,
            hovertemplate=(
                f"<b>{driver}</b><br>"
                "Lap Time: <b>%{customdata[0]}</b><br>"
                "Lap %{customdata[1]} · %{customdata[2]}<extra></extra>"
            ),
            showlegend=False,
        )
    )

    q1_t, med_t, q3_t, summary_text = build_pace_box_tooltip(driver, drv_df["LapTime"])
    fig.add_trace(
        go.Scatter(
            # Invisible markers at Q1/median/Q3 replace Plotly's raw-second box hover with M:SS.mmm
            x=[driver, driver, driver],
            y=[q1_t, med_t, q3_t],
            mode="markers",
            marker={"size": 22, "opacity": 0, "color": color},
            hovertext=[summary_text, summary_text, summary_text],
            hovertemplate="%{hovertext}<extra></extra>",
            hoverlabel={"bgcolor": "#141420", "bordercolor": color, "font": {"color": "#f1f1f4", "size": 12}},
            showlegend=False,
        )
    )


def build_race_pace_chart(pace_df, driver_order):
    if pace_df is None or pace_df.empty or not driver_order:
        return None

    fig = go.Figure()
    for driver in driver_order:
        drv_df = pace_df[pace_df["Driver"] == driver]
        if not drv_df.empty:
            add_driver_pace_traces(fig, driver, drv_df)

    tickvals, ticktext = build_laptime_ticks(pace_df["LapTime"].min(), pace_df["LapTime"].max())
    apply_f1_theme(fig, height=460)
    fig.update_layout(
        margin={"l": 68, "r": 24, "t": 26, "b": 50},
        xaxis_title="Driver (ordered by fastest median pace)",
        yaxis_title="Lap Time",
        showlegend=False,
    )
    fig.update_xaxes(categoryorder="array", categoryarray=driver_order, tickfont=MONO_TICKS)
    fig.update_yaxes(tickmode="array", tickvals=tickvals, ticktext=ticktext, tickfont=MONO_TICKS)
    return figure_to_html(fig)


def build_quali_tooltip(row, col, seg_label, quali_prefix):
    t_val = row[col]
    pos_text = f"P{int(row['Position'])}" if pd.notna(row["Position"]) else "NC"
    text = (
        f"<b>{row['Driver']}</b> ({pos_text})<br>"
        f"{seg_label} Best: <b>{format_lap_time(t_val)}</b>"
    )
    if col != "Q1" and pd.notna(row["Q1"]):
        diff = t_val - row["Q1"]
        sign = "+" if diff > 0 else ""
        text += f"<br>vs {quali_prefix}1: <b>{sign}{diff:.3f}s</b>"
    return text


def add_progression_lines(fig, prog_df):
    line_x = []
    line_y = []
    for _, row in prog_df.iterrows():
        times = [row[col] for col in ("Q1", "Q2", "Q3") if pd.notna(row[col])]
        if len(times) >= 2:
            # None breaks the line so each driver gets a separate vertical segment in one trace
            line_x += [row["Driver"], row["Driver"], None]
            line_y += [min(times), max(times), None]
    if line_x:
        fig.add_trace(
            go.Scatter(
                x=line_x,
                y=line_y,
                mode="lines",
                line={"color": "rgba(255,255,255,0.22)", "width": 2},
                hoverinfo="skip",
                showlegend=False,
            )
        )


def add_quali_dividers(fig, num_drivers, quali_prefix, q2_size, q3_size):
    if num_drivers > q3_size:
        fig.add_annotation(
            x=0,
            y=1.02,
            xref="x",
            yref="paper",
            xanchor="left",
            text=f"Reached {quali_prefix}3 (Top {q3_size})",
            showarrow=False,
            font={"color": CYAN, "size": 10.5, "family": MONO},
        )
        add_cutoff_line(fig, f"Eliminated in {quali_prefix}2 →", "top right", x=q3_size - 0.5)
    if num_drivers > q2_size:
        add_cutoff_line(fig, f"Eliminated in {quali_prefix}1 →", "top right", x=q2_size - 0.5)


def build_qualifying_progression_chart(prog_df, quali_prefix="Q", q2_size=15, q3_size=10):
    if prog_df is None or prog_df.empty:
        return None

    fig = go.Figure()
    driver_order = prog_df["Driver"].tolist()
    add_progression_lines(fig, prog_df)

    segment_styles = [
        ("Q1", f"{quali_prefix}1", "#A855F7", "circle", 9),
        ("Q2", f"{quali_prefix}2", "#FACC15", "diamond", 9),
        ("Q3", f"{quali_prefix}3", "#E10600", "circle", 10),
    ]
    all_times = []
    for col, seg_label, color, symbol, size in segment_styles:
        subset = prog_df[prog_df[col].notna()]
        if subset.empty:
            continue
        texts = [build_quali_tooltip(row, col, seg_label, quali_prefix) for _, row in subset.iterrows()]
        all_times += subset[col].tolist()
        fig.add_trace(
            go.Scatter(
                x=subset["Driver"], y=subset[col], mode="markers", name=seg_label,
                marker={"color": color, "size": size, "symbol": symbol, "line": {"color": "#0b0b10", "width": 1}},
                hovertext=texts, hovertemplate="%{hovertext}<extra></extra>",
            )
        )

    if not all_times:
        return None

    tickvals, ticktext = build_laptime_ticks(min(all_times), max(all_times))
    apply_f1_theme(fig, height=470)
    fig.update_layout(
        margin={"l": 68, "r": 24, "t": 48, "b": 52},
        yaxis_title="Best Lap Time",
        legend=TOP_LEGEND,
    )
    fig.update_xaxes(categoryorder="array", categoryarray=driver_order, tickfont=MONO_TICKS)
    fig.update_yaxes(tickmode="array", tickvals=tickvals, ticktext=ticktext, tickfont=MONO_TICKS)
    add_quali_dividers(fig, len(driver_order), quali_prefix, q2_size, q3_size)
    return figure_to_html(fig)


def build_qualifying_gap_chart(gap_df, segment_label, cutoff_pos=None):
    if gap_df is None or gap_df.empty:
        return None

    bar_texts = [f"{g} ({t})" for g, t in zip(gap_df["GapStr"], gap_df["BestTimeStr"])]
    customdata = list(
        zip(gap_df["SegmentPos"], gap_df["Driver"], gap_df["Team"], gap_df["BestTimeStr"], gap_df["GapStr"])
    )

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=gap_df["Label"],
            x=gap_df["Gap"],
            orientation="h",
            marker={"color": gap_df["Color"], "line": {"color": "rgba(255,255,255,0.18)", "width": 0.7}},
            text=bar_texts,
            textposition="outside",
            textfont={"size": 11, "color": "#e6e6f0", "family": MONO},
            customdata=customdata,
            hovertemplate=(
                "<b>P%{customdata[0]} %{customdata[1]}</b> (%{customdata[2]})<br>"
                + segment_label
                + " Best: <b>%{customdata[3]}</b><br>"
                "Gap to Fastest: <b>%{customdata[4]}</b><extra></extra>"
            ),
        )
    )

    right_limit = max(0.35, gap_df["Gap"].max() * 1.38)
    apply_f1_theme(fig, height=max(360, len(gap_df) * 28 + 80))
    fig.update_layout(
        margin={"l": 82, "r": 120, "t": 22, "b": 48},
        xaxis_title=f"Gap to Fastest in {segment_label} (seconds)",
        yaxis_title="",
        showlegend=False,
        bargap=0.28,
    )
    fig.update_xaxes(range=[0, right_limit])
    fig.update_yaxes(
        categoryorder="array", categoryarray=gap_df["Label"].tolist(), autorange="reversed", tickfont=MONO_TICKS
    )
    if cutoff_pos is not None and len(gap_df) > cutoff_pos:
        add_cutoff_line(fig, f"▼ Eliminated in {segment_label} (P{cutoff_pos + 1}+)", "bottom right", y=cutoff_pos - 0.5)
    return figure_to_html(fig)


def add_driver_position_trace(fig, grp, driver, color, dash):
    hovertemplate = (
        f"<b>{driver}</b><br>"
        "Lap: %{x:.0f}<br>"
        "Position: <b>P%{y}</b><extra></extra>"
    )
    fig.add_trace(
        go.Scatter(
            x=grp["LapNumber"],
            y=grp["Position"],
            name=driver,
            mode="lines+markers" if len(grp) <= 85 else "lines",
            line={"color": color, "width": 2.3, "dash": dash, "shape": "linear"},
            marker={"size": 3.5},
            hovertemplate=hovertemplate,
        )
    )
    fig.add_annotation(
        x=grp["LapNumber"].iloc[-1],
        y=grp["Position"].iloc[-1],
        xanchor="left",
        xshift=6,
        text=f"<b>{driver}</b>",
        showarrow=False,
        font={"color": color, "size": 10, "family": MONO},
    )


def build_position_changes_chart(pos_df, session, driver_order, max_drivers=None):
    if pos_df is None or pos_df.empty:
        return None

    present = set(pos_df["Driver"])
    final_order = [d for d in driver_order if d in present]
    for d in sorted(present):
        if d not in final_order:
            final_order.append(d)
    if max_drivers:
        final_order = final_order[:max_drivers]

    fig = go.Figure()
    seen_teams = set()
    for driver in final_order:
        grp = pos_df[pos_df["Driver"] == driver].sort_values("LapNumber")
        team = session.driver_teams.get(driver, "")
        color = session.driver_colors.get(driver, "#FFFFFF")
        dash = "solid"
        # Second car from the same team gets a dashed line
        if team in seen_teams:
            dash = "dash"
        elif team:
            seen_teams.add(team)
        add_driver_position_trace(fig, grp, driver, color, dash)

    plotted = pos_df[pos_df["Driver"].isin(final_order)]
    max_pos = int(plotted["Position"].max())
    min_x = pos_df["LapNumber"].min()
    max_x = pos_df["LapNumber"].max()
    pad_x = max(1.0, (max_x - min_x) * 0.08)

    apply_f1_theme(fig, height=520)
    fig.update_layout(
        margin={"l": 58, "r": 48, "t": 26, "b": 48},
        xaxis_title="Lap Number",
        yaxis_title="Position",
        hovermode="closest",
        showlegend=False,
    )
    fig.update_xaxes(range=[min_x, max_x + pad_x])
    fig.update_yaxes(autorange="reversed", tickmode="linear", tick0=1, dtick=1, range=[max_pos + 0.6, 0.4])
    return figure_to_html(fig)
