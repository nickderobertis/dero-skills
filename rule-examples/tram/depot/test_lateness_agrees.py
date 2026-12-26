import re
from pathlib import Path

from export import LATE_AFTER_MINUTES

BOARD = Path(__file__).parents[1] / "board" / "src" / "lateness.ts"


def test_the_board_and_the_depot_call_the_same_tram_late():
    source = BOARD.read_text(encoding="utf-8")
    declared = re.search(r"LATE_AFTER_MINUTES = (\d+);", source)
    assert declared is not None
    assert int(declared.group(1)) == LATE_AFTER_MINUTES
