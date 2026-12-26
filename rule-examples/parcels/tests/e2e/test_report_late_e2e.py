"""The evening report, run as the scheduler runs it."""

import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "report_late.py"


def test_a_day_without_parcels_has_an_exit_status_of_its_own(tmp_path):
    (tmp_path / "parcels.json").write_text("[]", encoding="utf-8")
    done = subprocess.run(
        ["uv", "run", "--quiet", "--no-project", str(SCRIPT), str(tmp_path)],
        capture_output=True,
        text=True,
    )
    assert (done.returncode, done.stdout) == (3, "")
