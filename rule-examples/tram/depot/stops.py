"""Write the stops file the platform board reads."""

import csv
from collections.abc import Iterable
from pathlib import Path

STOP_COLUMNS = ("number", "name", "platforms")


def write_stops(stops: Iterable[tuple[int, str, int]], target: Path) -> None:
    with target.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(STOP_COLUMNS)
        writer.writerows(stops)
