"""The evening's weight: parcels handed in at the counter, then the scheduled script."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from counter import hand_in  # noqa: E402 - the path above has to come first


def test_the_weights_of_the_day_are_added_up(tmp_path):
    day_file = tmp_path / "day.jsonl"
    hand_in("P-1", 4, day_file)
    hand_in("P-2", 3, day_file)
    done = subprocess.run(
        ["uv", "run", "--quiet", "--no-project", SCRIPTS / "total_weight.py", day_file],
        capture_output=True,
        text=True,
    )
    assert (done.returncode, done.stdout) == (0, "7\n")


def test_the_counter_refuses_a_parcel_without_a_weight(tmp_path):
    day_file = tmp_path / "day.jsonl"
    with pytest.raises(ValueError, match="weigh P-1 again"):
        hand_in("P-1", 0, day_file)
    assert not day_file.exists()
