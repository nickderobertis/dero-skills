"""Write the departures file the platform board reads."""

import csv
from collections.abc import Iterable
from pathlib import Path

COLUMNS = ("stop", "line", "due", "status")

LATE_AFTER_MINUTES = 3


def status_of(minutes_behind: int) -> str:
    if minutes_behind > LATE_AFTER_MINUTES:
        return "late"
    return "early" if minutes_behind < 0 else "on_time"


def write_departures(rows: Iterable[tuple[str, int, str, int]], target: Path) -> None:
    with target.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        for stop, line, due, minutes_behind in rows:
            writer.writerow((stop, line, due, status_of(minutes_behind)))
