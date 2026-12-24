"""Delete the printed-label files of parcels delivered more than 90 days ago.

Runs every night from the shop's scheduler.
"""

import json
import sys
import time
from pathlib import Path

KEEP_SECONDS = 90 * 24 * 60 * 60


def main(store: Path) -> int:
    parcels = json.loads((store / "parcels.json").read_text(encoding="utf-8"))
    oldest_kept = time.time() - KEEP_SECONDS
    for parcel in parcels:
        delivered = parcel.get("delivered_at")
        if delivered is not None and delivered < oldest_kept:
            (store / "labels" / f"{parcel['id']}.pdf").unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
