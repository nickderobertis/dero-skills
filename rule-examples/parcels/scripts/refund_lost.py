"""Print what the shop refunds for each lost parcel, for the scheduled run every night.

The bank pays out what this prints.
"""

import json
import sys
from pathlib import Path

UNINSURED_LIMIT = 50


def refund(parcel: dict) -> int:
    if parcel["insured"]:
        return parcel["value"]
    return min(parcel["value"], UNINSURED_LIMIT)


def main(parcels_file: Path) -> int:
    for parcel in json.loads(parcels_file.read_text(encoding="utf-8")):
        if not parcel["lost"]:
            continue
        print(parcel["id"], refund(parcel))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
