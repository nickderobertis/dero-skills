"""Draw a poster of each line's timetable, to look at before the printer gets it."""

import sys
from pathlib import Path

DRAFTS = Path(__file__).parent / "drafts"


def draw(line: str, times: list[str]) -> None:
    DRAFTS.mkdir(exist_ok=True)
    (DRAFTS / f"line-{line}.txt").write_text("\n".join(times), encoding="utf-8")


if __name__ == "__main__":
    draw(sys.argv[1], sys.argv[2:])
