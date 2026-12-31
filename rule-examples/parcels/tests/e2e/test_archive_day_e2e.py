"""The nightly archive, run as the scheduler runs it, on real files."""

import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "archive_day.py"


def test_the_day_is_copied_to_the_archive(tmp_path):
    day_file = tmp_path / "day.json"
    day_file.write_text('[{"id": "P-1"}]', encoding="utf-8")
    archive = tmp_path / "archive"
    archive.mkdir()
    done = subprocess.run(
        ["uv", "run", "--quiet", "--no-project", str(SCRIPT), day_file, archive],
        capture_output=True,
        text=True,
    )
    assert (done.returncode, done.stderr) == (0, "")
    copied = archive / "day.json"
    assert copied.read_text(encoding="utf-8") == '[{"id": "P-1"}]'
