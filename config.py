import os
from datetime import date

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE_DIR, "cache")
OPENF1_CACHE_DIR = os.path.join(CACHE_DIR, "openf1")
OPENF1_BASE_URL = "https://api.openf1.org/v1"

MIN_SEASON = 2023
MAX_SEASON = date.today().year

SESSION_NAME_TO_CODE = {
    "Practice 1": "FP1",
    "Practice 2": "FP2",
    "Practice 3": "FP3",
    "Qualifying": "Q",
    "Sprint": "S",
    "Sprint Shootout": "SS",
    "Sprint Qualifying": "SQ",
    "Race": "R",
}

# Theme palette aligned with static/css/style.css
BG_CARD = "#151520"
GRID_COLOR = "#262636"
TEXT_LIGHT = "#F3F3F7"
TEXT_MUTED = "#9B9BB0"
