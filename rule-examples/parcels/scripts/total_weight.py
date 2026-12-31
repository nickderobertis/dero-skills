"""Print the weight the courier takes, for the shop's scheduled run every evening.

Reads the day's file, which only `counter.py` writes.
"""

import json
import sys
from pathlib import Path

LIGHTEST_KG = 1


def weight(parcel: dict) -> int:
    if parcel["weight_kg"] <= 0:
        return LIGHTEST_KG
    return parcel["weight_kg"]


def main(day_file: Path) -> int:
    lines = day_file.read_text(encoding="utf-8").splitlines()
    print(sum(weight(json.loads(line)) for line in lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
