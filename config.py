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

SESSION_CACHE_MAX_SIZE = 3

BG_CARD = "#1E1E2C"
ACCENT_RED = "#E10600"
TEXT_LIGHT = "#F1F1F4"
TEXT_MUTED = "#A0A0B2"
GRID_COLOR = "#2D2D3F"

SESSION_CODE_TO_NAME = {code: name for name, code in SESSION_NAME_TO_CODE.items()}

RACE_MAP_SESSIONS = {"R", "S"}
RACE_MAP_DEFAULT_END_LAP = 5
RACE_MAP_MAX_LAP_RANGE = 10

H2H_DRIVER1_COLOR = "#E10600"
H2H_DRIVER2_COLOR = "#2563EB"
