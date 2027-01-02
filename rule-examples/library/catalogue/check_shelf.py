"""Report the books that stand on no shelf, which no reader can find."""

import csv
import sys

with open(sys.argv[1], encoding="utf-8") as file:
    lost = [row["title"] for row in csv.DictReader(file) if not row["shelf"]]
for title in lost:
    print(f"{title} has no shelf")
raise SystemExit(bool(lost))
