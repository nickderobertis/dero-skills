import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "collect.py"


def collect(folder: Path, fines: str) -> tuple[int, str]:
    (folder / "fines.csv").write_text(f"member,age,loan,account\n{fines}", encoding="utf-8")
    command = [sys.executable, SCRIPT, folder / "fines.csv", folder / "order.csv"]
    done = subprocess.run(command, capture_output=True, text=True)
    return done.returncode, done.stdout


def test_a_child_is_not_charged(tmp_path):
    assert collect(tmp_path, "Ada,9,20,NL01\n") == (1, "Ada is a child and would pay\n")
    assert not (tmp_path / "order.csv").exists()


def test_a_member_without_an_account_is_not_charged(tmp_path):
    assert collect(tmp_path, "Cem,30,22,\n") == (1, "Cem has no account\n")
    assert not (tmp_path / "order.csv").exists()


def test_right_fines_go_to_the_bank(tmp_path):
    assert collect(tmp_path, "Ben,40,21,NL02\n") == (0, "")
    assert (tmp_path / "order.csv").exists()
