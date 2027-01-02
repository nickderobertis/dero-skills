"""Report the children whose fine would be collected, though children pay none."""

import csv
import sys

with open(sys.argv[1], encoding="utf-8") as file:
    for row in csv.DictReader(file):
        if int(row["age"]) < 14:
            print(f"{row['member']} is a child and would pay")
