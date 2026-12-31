"""The morning's shelf list, run as the scheduler runs it."""

import json
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "shelf_list.py"


def shelf_list(tmp_path: Path, **parcel: object) -> str:
    parcels = tmp_path / "parcels.json"
    plain = {"id": "P-1", "kind": "box", "weight_kg": 2, "cold": False}
    parcels.write_text(json.dumps([plain | parcel]), encoding="utf-8")
    done = subprocess.run(
        ["uv", "run", "--quiet", "--no-project", str(SCRIPT), str(parcels)],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def test_a_box_is_on_its_shelf(tmp_path):
    assert "shelf B" in shelf_list(tmp_path)


def test_a_heavy_parcel_asks_for_two_people(tmp_path):
    assert "two people" in shelf_list(tmp_path, weight_kg=25)


def test_a_cold_parcel_is_in_the_fridge(tmp_path):
    assert "FRIDGE" in shelf_list(tmp_path, cold=True)
