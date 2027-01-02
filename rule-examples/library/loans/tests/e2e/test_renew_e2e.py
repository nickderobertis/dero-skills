import sqlite3
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "renew.py"


def test_only_a_loan_nobody_waits_for_is_renewed(tmp_path):
    database = tmp_path / "loans.db"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE loans (title, days_left, waiting)")
        loans = [("Emil", 0, 0), ("Heidi", 0, 2), ("Momo", 3, 0)]
        connection.executemany("INSERT INTO loans VALUES (?, ?, ?)", loans)
    subprocess.run([sys.executable, SCRIPT, database], check=True)
    with sqlite3.connect(database) as connection:
        kept = connection.execute("SELECT title, days_left FROM loans ORDER BY title").fetchall()
    assert kept == [("Emil", 7), ("Heidi", 0), ("Momo", 3)]
