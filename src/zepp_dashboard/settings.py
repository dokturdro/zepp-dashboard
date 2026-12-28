"""Personal settings, kept in a file in the user's profile."""

import json
import os
from pathlib import Path

ZONES_FILE = Path(os.environ.get("APPDATA", Path.home() / ".config")) / "zepp-dashboard" / "zones.json"


def save_zones(lower_bounds: list[int]) -> None:
    ZONES_FILE.parent.mkdir(parents=True, exist_ok=True)
    ZONES_FILE.write_text(json.dumps(lower_bounds))


def reset_zones() -> None:
    ZONES_FILE.unlink(missing_ok=True)


def load_zones() -> list[int] | None:
    """The lowest bpm of heart rate zones 1 to 5 or 1 to 7, or None to use the zones Zepp stored with each workout."""
    return json.loads(ZONES_FILE.read_text()) if ZONES_FILE.exists() else None
