"""Renew by a week every loan that ends today and that nobody waits for, every night."""

import sqlite3
import sys


def main(database: str) -> int:
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE loans SET days_left = 7 WHERE days_left = 0 AND waiting = 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
