import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from charge_fines import fine_cents  # noqa: E402 - the path above has to come first


def test_a_fine_stops_growing_after_thirty_days():
    assert fine_cents(30) == 300
    assert fine_cents(31) == 300
    assert fine_cents(400) == 300
