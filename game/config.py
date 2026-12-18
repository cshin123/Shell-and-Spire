"""Global constants."""
import os
from pathlib import Path

TITLE = "Shell & Spire"
W, H = 640, 360        # internal resolution; the window scales it up with crisp pixels
TILE = 32
FPS = 60

ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = ROOT / "content"
APP_DIR = Path(os.environ.get("SHELL_SPIRE_HOME", str(Path.home() / ".shell_and_spire")))

# UI palette
BG = (12, 12, 24)
PANEL = (22, 30, 66)
PANEL_DARK = (14, 18, 40)
BORDER = (226, 226, 240)
TEXT = (240, 238, 228)
DIM = (176, 180, 210)
ACCENT = (250, 210, 90)
GOOD = (110, 220, 120)
BAD = (235, 95, 95)
BLUE = (170, 225, 255)  # light cyan: readable on the blue windows
WIN_TOP = (72, 82, 210)     # window gradient
WIN_BOTTOM = (22, 24, 112)
TERM_BG = (8, 10, 14)
TERM_TEXT = (190, 235, 190)

MASTERY_COLORS = {
    "Unseen": (70, 70, 90),
    "Learning": (220, 150, 60),
    "Familiar": (230, 210, 80),
    "Proficient": (120, 210, 120),
    "Mastered": (110, 190, 250),
}

ENCOUNTER_RATES = {"Low": 0.5, "Normal": 1.0, "High": 1.7}
