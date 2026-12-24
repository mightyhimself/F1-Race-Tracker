from urllib.parse import parse_qs

from dash import html

STYLESHEETS = [
    "https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css",
    "https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;600&family=Titillium+Web:wght@400;600;700;900&display=swap",
    "/static/css/style.css",
]

DASH_INDEX_STRING = """<!DOCTYPE html>
<html lang="en" data-bs-theme="dark">
  <head>
    {%metas%}
    <title>{%title%}</title>
    {%favicon%}
    {%css%}
  </head>
  <body class="dash-embed-body">
    {%app_entry%}
    <footer>
      {%config%}
      {%scripts%}
      {%renderer%}
    </footer>
  </body>
</html>
"""


def parse_session_from_search(search):
    if not search:
        return None

    params = parse_qs(search.lstrip("?"))
    year = params.get("year", [""])[0].strip()
    gp_name = params.get("gp", [""])[0].strip()
    session_code = params.get("session", [""])[0].strip()

    if not year or not gp_name or not session_code:
        return None

    try:
        return int(year), gp_name, session_code
    except ValueError:
        return None


def show_warning(message):
    return html.Div(message, className="alert alert-warning mb-3")


def make_kpi_card(
    title,
    value,
    subtitle,
    dot_color=None,
    border_color=None,
    value_color=None,
    subtitle_mono=False,
):
    if dot_color:
        dot = html.Span(className="team-dot", style={"backgroundColor": dot_color})
        label = html.Div(
            [dot, title],
            className="console-label mb-1 d-flex align-items-center gap-2",
        )
    else:
        label = html.Div(title, className="console-label mb-1")

    card_style = {"borderTopColor": border_color} if border_color else None
    value_style = {"color": value_color} if value_color else None
    subtitle_class = "small text-muted mt-1"
    if subtitle_mono:
        subtitle_class += " font-mono"

    card_content = [
        label,
        html.Div(value, className="kpi-value font-mono", style=value_style),
        html.Div(subtitle, className=subtitle_class),
    ]
    card = html.Div(card_content, className="kpi-card p-3 rounded-3 h-100", style=card_style)
    return html.Div(card, className="col-sm-6 col-xl-3")


def register_dash_apps(flask_app):
    from dash_apps.h2h_app import register_h2h_app
    from dash_apps.race_map_app import register_race_map_app

    register_h2h_app(flask_app)
    register_race_map_app(flask_app)
