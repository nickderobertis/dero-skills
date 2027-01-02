"""Write the page of today's free rooms, which the screen in the hall shows all day."""

import json
import sys
from html import escape
from pathlib import Path


def rooms_page(rooms: list[dict]) -> str:
    rows = []
    for room in rooms:
        if room["booked"]:
            continue
        shade = "#f4f5f7" if len(rows) % 2 else "#ffffff"
        rows.append(f'<li style="background: {shade}">{escape(room["name"])}</li>')
    return f"<ul>{''.join(rows)}</ul>"


if __name__ == "__main__":
    found = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    Path(sys.argv[2]).write_text(rooms_page(found), encoding="utf-8")
