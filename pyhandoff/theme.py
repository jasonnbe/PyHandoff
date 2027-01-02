import os

from rich.console import Console
from rich.theme import Theme


# ============================================================
# PyHandoff Color Palette
# ============================================================

GREEN = "#50FA7B"
ORANGE = "#FF9F43"
RED = "#FF5555"
WHITE = "#F8F8F2"
BLUE = "#61AFEF"
YELLOW = "#F1FA8C"
PURPLE = "#BD93F9"
GRAY = "#808A9D"


# ============================================================
# Terminal Theme
# ============================================================

THEME = Theme({

    # Green - File structure
    "structure": GREEN,
    "directory": f"bold {GREEN}",
    "filename": GREEN,
    "success": f"bold {GREEN}",

    # Orange - Warnings
    "warning": f"bold {ORANGE}",

    # Red - Errors
    "error": f"bold {RED}",

    # White - Normal text
    "normal": WHITE,
    "detail": WHITE,

    # Blue - Inspection
    "inspection": f"bold {BLUE}",
    "info": BLUE,

    # Yellow - Rules and numbers
    "rule": f"bold {YELLOW}",
    "number": f"bold {YELLOW}",
    "input": f"bold {YELLOW}",

    # Purple - Branding and summary
    "logo": f"bold {PURPLE}",
    "project": f"bold {PURPLE}",
    "summary": f"bold {PURPLE}",

    # Gray - Secondary information
    "muted": GRAY,
    "separator": GRAY,
    "skip": GRAY,
})


# ============================================================
# Global Rich Console
# ============================================================

def create_console():
    # PyCharm's Run window can render ANSI even when stdout is not a TTY.
    force = os.getenv("PYHANDOFF_FORCE_COLOR", "").strip().lower() in {
        "1", "true", "yes", "on",
    }
    return Console(
        theme=THEME,
        force_terminal=True if force else None,
        color_system="truecolor" if force else "auto",
        legacy_windows=False if force else None,
        no_color=False if force else None,
        highlight=False,
        markup=False,
    )


console = create_console()
