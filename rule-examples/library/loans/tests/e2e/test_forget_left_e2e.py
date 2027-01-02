import sqlite3
import subprocess
import sys
from pathlib import Path

LOANS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(LOANS / "tests" / "support"))

from filled_database import filled_database  # noqa: E402 - the path above has to come first


def test_only_the_loans_of_those_who_left_are_deleted(tmp_path):
    database = filled_database(tmp_path / "loans.db")
    subprocess.run([sys.executable, LOANS / "forget_left.py", database], check=True)
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT id FROM loans").fetchall() == [(10,)]
