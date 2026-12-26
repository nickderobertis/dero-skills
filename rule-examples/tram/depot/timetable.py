"""Read the timetable of one line."""

import json
from pathlib import Path


def load(path: Path) -> list[str]:
    """The departure times of a timetable file, earliest first, cancelled ones left out."""
    data = json.loads(path.read_text(encoding="utf-8"))
    items = [item for item in data["departures"] if not item["cancelled"]]
    result = sorted(item["due"] for item in items)
    return result
