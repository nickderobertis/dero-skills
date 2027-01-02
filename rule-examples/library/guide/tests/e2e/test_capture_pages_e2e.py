import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "capture_pages.py"


def test_the_guide_lists_a_picture_of_each_page(tmp_path):
    for name in ("search", "shelf"):
        (tmp_path / f"{name}.html").write_text(f"<h1>{name}</h1><input>", encoding="utf-8")
    subprocess.run([sys.executable, SCRIPT, tmp_path.as_uri(), tmp_path], check=True)
    listed = json.loads((tmp_path / "pictures.json").read_text())
    assert listed == ["search.png", "shelf.png"]
    assert all((tmp_path / name).read_bytes().startswith(b"\x89PNG") for name in listed)
