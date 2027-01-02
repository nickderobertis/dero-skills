import sqlite3
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "charge_fines.py"


def test_a_late_loan_is_charged_for_each_day(tmp_path):
    database = tmp_path / "loans.db"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE loans (id, days_late, fine_cents)")
        connection.execute("INSERT INTO loans VALUES (1, 4, 0)")
    subprocess.run([sys.executable, SCRIPT, database], check=True)
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT fine_cents FROM loans").fetchall() == [(40,)]
