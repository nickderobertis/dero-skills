import json
import re
from pathlib import Path

from stops import STOP_COLUMNS

BOARD = Path(__file__).parents[1] / "board" / "src" / "stopColumns.ts"


def test_the_board_reads_the_columns_the_depot_writes():
    source = BOARD.read_text(encoding="utf-8")
    listed = re.search(r"STOP_COLUMNS = (\[.*?\])", source, re.DOTALL)
    assert listed is not None
    assert tuple(json.loads(listed.group(1))) == STOP_COLUMNS
