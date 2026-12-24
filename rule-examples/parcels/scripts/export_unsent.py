"""Print the ids of the parcels that have not been sent, one per line.

Runs every morning from the shop's scheduler, whose output the courier collects.
"""

import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: export_unsent.py PARCELS_JSON", file=sys.stderr)
        return 2
    path = Path(argv[0])
    if not path.is_file():
        print(f"no parcel list at {path}; run the evening export first", file=sys.stderr)
        return 1
    for parcel in json.loads(path.read_text(encoding="utf-8")):
        if parcel["sent_at"] is None:
            print(parcel["id"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
