"""Count the tickets each machine sold, from the report it sends at night."""

import json

# Copied from `src/report.h` of the ticket-machine firmware, a repository of its own.
SALE_KINDS = ("single", "day", "week")


def tickets_sold(report: str) -> int:
    sales = json.loads(report)["sales"]
    return sum(sale["count"] for sale in sales if sale["kind"] in SALE_KINDS)
