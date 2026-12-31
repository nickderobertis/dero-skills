"""Decide when the depot's trams are heated."""

from datetime import datetime, timedelta


def heating_start(first_departure: datetime) -> datetime:
    # What we do here is that we start the heating a good while before the first tram
    # leaves, namely ninety minutes before it, and the reason that we do so is that the
    # older trams in the depot are rather slow to get warm, and passengers who got into a
    # cold tram in the morning have complained to the office about it.
    return first_departure - timedelta(minutes=90)
