"""Report the books whose ISBN is not thirteen digits long."""

import csv
import sys

with open(sys.argv[1], encoding="utf-8") as file:
    wrong = [row["title"] for row in csv.DictReader(file) if len(row["isbn"]) != 13]
for title in wrong:
    print(f"{title} has a wrong ISBN")
raise SystemExit(bool(wrong))
