"""The day a parcel handed in today is sent."""

from datetime import date, timedelta

SUNDAY = 6


def sending_day(handed_in: date) -> date:
    if handed_in.weekday() == SUNDAY:
        return handed_in + timedelta(days=1)
    return handed_in
