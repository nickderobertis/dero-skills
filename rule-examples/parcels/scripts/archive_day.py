"""Copy the day's parcels to the archive, for the shop's scheduled run every night.

The scheduler rings the shop when a run exits with anything but 0.
"""

import shutil
import sys
from pathlib import Path


def main(day_file: Path, archive: Path) -> int:
    copied = archive / day_file.name
    shutil.copy2(day_file, copied)
    if copied.read_bytes() != day_file.read_bytes():
        raise SystemExit(f"{copied} is damaged; change the archive disk")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2])))
