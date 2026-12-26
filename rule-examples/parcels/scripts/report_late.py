"""Print the parcels that are late, for the evening's scheduled run."""

import json
import logging
import sys
import time
from pathlib import Path

LATE_AFTER_SECONDS = 3 * 24 * 60 * 60

log = logging.getLogger("report_late")


def main(store: Path) -> int:
    parcels_file = store / "parcels.json"
    if not parcels_file.is_file():
        print(f"no parcels at {parcels_file}; run the export", file=sys.stderr)
        return 1
    parcels = json.loads(parcels_file.read_text(encoding="utf-8"))
    oldest_on_time = time.time() - LATE_AFTER_SECONDS
    late = [p["id"] for p in parcels if p["sent_at"] and p["sent_at"] < oldest_on_time]
    log.info("read %d parcels", len(parcels))
    print("Late:", ", ".join(late))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
