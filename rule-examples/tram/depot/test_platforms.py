import json
import re
from pathlib import Path

from platforms import PLATFORM_COLUMNS, write_platforms

BOARD = Path(__file__).parents[1] / "board" / "src" / "platformColumns.ts"


def test_the_board_reads_the_columns_the_depot_writes():
    source = BOARD.read_text(encoding="utf-8")
    listed = re.search(r"PLATFORM_COLUMNS = (\[.*?\])", source, re.DOTALL)
    assert listed is not None
    assert tuple(json.loads(listed.group(1))) == PLATFORM_COLUMNS


def test_a_platform_is_written_under_the_header(tmp_path):
    target = tmp_path / "platforms.csv"
    write_platforms([(14, "north", 30)], target)
    assert target.read_text(encoding="utf-8") == "stop,platform,length\n14,north,30\n"
