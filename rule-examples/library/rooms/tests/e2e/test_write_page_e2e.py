import json
import re
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "write_page.py"


def test_the_page_names_the_free_rooms(tmp_path):
    rooms, page = tmp_path / "rooms.json", tmp_path / "rooms.html"
    names = {"Attic": False, "Cellar": True, "Hall": False}
    rooms.write_text(json.dumps([{"name": n, "booked": b} for n, b in names.items()]))
    subprocess.run([sys.executable, SCRIPT, rooms, page], check=True)
    assert re.findall(r">(\w+)</li>", page.read_text(encoding="utf-8")) == ["Attic", "Hall"]
