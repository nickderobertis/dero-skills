import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "run_checks.py"


def run(catalogue: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, SCRIPT, catalogue], capture_output=True, text=True)


def test_a_wrong_isbn_is_reported(tmp_path):
    catalogue = tmp_path / "catalogue.csv"
    catalogue.write_text("title,isbn,shelf\nHeidi,123,A1\n", encoding="utf-8")
    done = run(catalogue)
    assert (done.returncode, done.stdout) == (1, "Heidi has a wrong ISBN\n")


def test_a_sound_catalogue_passes(tmp_path):
    catalogue = tmp_path / "catalogue.csv"
    catalogue.write_text("title,isbn,shelf\nHeidi,9780140366792,A1\n", encoding="utf-8")
    assert run(catalogue).returncode == 0
