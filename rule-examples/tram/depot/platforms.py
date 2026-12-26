"""Write the platforms file the platform board reads."""

import csv
from collections.abc import Iterable
from pathlib import Path

PLATFORM_COLUMNS = ("stop", "platform", "length")


def write_platforms(platforms: Iterable[tuple[int, str, int]], target: Path) -> None:
    with target.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(PLATFORM_COLUMNS)
        writer.writerows(platforms)
