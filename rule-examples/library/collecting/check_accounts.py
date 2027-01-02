"""Report the members without a bank account, whose fine the bank would send back."""

import csv
import sys

with open(sys.argv[1], encoding="utf-8") as file:
    for row in csv.DictReader(file):
        if not row["account"]:
            print(f"{row['member']} has no account")
