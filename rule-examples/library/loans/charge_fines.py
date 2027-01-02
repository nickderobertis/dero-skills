"""Charge the fines of the overdue loans, every night at two.

Members pay what this writes: the desk reads `fine_cents` and asks nobody.
"""

import sqlite3
import sys


def fine_cents(days_late: int) -> int:
    if days_late > 30:
        return 300
    return days_late * 10


def main(database: str) -> int:
    with sqlite3.connect(database) as connection:
        loans = connection.execute("SELECT id, days_late FROM loans").fetchall()
        for loan, days_late in loans:
            fine = fine_cents(days_late)
            connection.execute("UPDATE loans SET fine_cents = ? WHERE id = ?", (fine, loan))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
