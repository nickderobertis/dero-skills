"""Print the shelf of each parcel, for the shop's scheduled run every morning."""

import json
import sys
from pathlib import Path

SHELVES = {"letter": "A", "box": "B", "tube": "C", "crate": "D"}


def line_for(parcel: dict) -> str:
    line = f"{parcel['id']} shelf {SHELVES[parcel['kind']]}"
    if parcel["weight_kg"] > 20:
        line += ", two people"
    if parcel["cold"]:
        line = f"FRIDGE {line}"
    return line


def main(parcels_file: Path) -> int:
    for parcel in json.loads(parcels_file.read_text(encoding="utf-8")):
        print(line_for(parcel))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
