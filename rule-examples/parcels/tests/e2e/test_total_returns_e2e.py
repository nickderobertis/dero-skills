"""The night's total of returned parcels, run as the scheduler runs it."""

import json
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "total_returns.py"


def total(returns_file: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "run", "--quiet", "--no-project", str(SCRIPT), str(returns_file)],
        capture_output=True,
        text=True,
    )


def test_the_refunds_are_added_up(tmp_path):
    returns = tmp_path / "returns.json"
    parcels = [{"refund": 4, "sign": "£"}, {"refund": 3, "sign": "£"}]
    returns.write_text(json.dumps(parcels), encoding="utf-8")
    done = total(returns)
    assert (done.returncode, done.stdout) == (0, "£7\n")


def test_missing_returns_fail_and_name_the_next_step(tmp_path):
    done = total(tmp_path / "returns.json")
    assert (done.returncode, done.stdout) == (1, "")
    assert "cannot read the returns" in done.stderr
    assert "run the evening export again" in done.stderr
