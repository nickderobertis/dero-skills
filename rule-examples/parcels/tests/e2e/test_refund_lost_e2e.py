"""The refunds of lost parcels, run as the scheduler runs it."""

import json
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "refund_lost.py"


def refunds(tmp_path: Path, **parcel: object) -> str:
    parcels = tmp_path / "parcels.json"
    plain = {"id": "P-1", "lost": True, "insured": False, "value": 20}
    parcels.write_text(json.dumps([plain | parcel]), encoding="utf-8")
    done = subprocess.run(
        ["uv", "run", "--quiet", "--no-project", str(SCRIPT), str(parcels)],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def test_a_cheap_uninsured_parcel_is_refunded_at_its_value(tmp_path):
    assert refunds(tmp_path) == "P-1 20\n"


def test_a_dear_uninsured_parcel_is_refunded_up_to_the_limit(tmp_path):
    assert refunds(tmp_path, value=80) == "P-1 50\n"


def test_a_parcel_that_is_not_lost_is_not_refunded(tmp_path):
    assert refunds(tmp_path, lost=False) == ""
