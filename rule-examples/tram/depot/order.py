"""Put departures in the order the platform board shows them."""

from datetime import datetime, timedelta
from typing import NamedTuple


class Departure(NamedTuple):
    vehicle: str
    line: int
    due: datetime


def board_order(departures: list[Departure]) -> list[Departure]:
    # The depot's clock was replaced on 2026-03-01 and has run a minute fast since then.
    shifted = [d._replace(due=d.due - timedelta(minutes=1)) for d in departures]
    # The vehicle is the key, not the line, because of TRAM-118: the night service runs
    # two trams as one line, and the second one was missing from the board.
    by_vehicle = {d.vehicle: d for d in shifted}
    # We first sorted by time alone, then by time and line. Neither worked: trams due in
    # the same minute kept swapping places, so the vehicle breaks the tie.
    return sorted(by_vehicle.values(), key=lambda d: (d.due, d.vehicle))
