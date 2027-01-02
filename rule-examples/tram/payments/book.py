"""Book the card payments of the day from the file CityPay sends."""

import csv
from pathlib import Path

CITYPAY_PAID_STATES = ("SETTLED", "CAPTURED")


def paid_cents(citypay_file: Path) -> int:
    with citypay_file.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    return sum(int(row["amount"]) for row in rows if row["state"] in CITYPAY_PAID_STATES)
