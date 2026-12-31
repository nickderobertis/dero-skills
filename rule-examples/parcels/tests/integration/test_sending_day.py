"""The sending day, asked of the function that decides it."""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from sending_day import sending_day  # noqa: E402 - the path above has to come first


def test_a_parcel_handed_in_on_a_sunday_is_sent_on_monday():
    assert sending_day(date(2026, 3, 1)) == date(2026, 3, 2)


def test_a_parcel_handed_in_on_another_day_is_sent_the_same_day():
    assert sending_day(date(2026, 3, 3)) == date(2026, 3, 3)
