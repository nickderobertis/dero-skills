"""The morning export, run as the scheduler runs it, against real files."""

import json
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "export_unsent.py"


def export(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "run", "--quiet", "--no-project", str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


def test_only_unsent_parcels_are_printed_in_order(tmp_path):
    parcels = tmp_path / "parcels.json"
    parcels.write_text(
        json.dumps(
            [
                {"id": "P-1", "sent_at": None},
                {"id": "P-2", "sent_at": 1700000000},
                {"id": "P-3", "sent_at": None},
            ]
        ),
        encoding="utf-8",
    )
    done = export(str(parcels))
    assert (done.returncode, done.stdout, done.stderr) == (0, "P-1\nP-3\n", "")


def test_an_empty_list_prints_nothing(tmp_path):
    parcels = tmp_path / "parcels.json"
    parcels.write_text("[]", encoding="utf-8")
    done = export(str(parcels))
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_a_missing_list_fails_and_names_the_next_step(tmp_path):
    missing = tmp_path / "parcels.json"
    done = export(str(missing))
    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr == (
        f"no parcel list at {missing}; run the evening export first\n"
    )


def test_a_call_without_a_list_prints_its_usage():
    done = export()
    assert (done.returncode, done.stdout) == (2, "")
    assert done.stderr == "usage: export_unsent.py PARCELS_JSON\n"
