"""Delete the loans of the members who left, every night at three."""

import sqlite3
import sys


def main(database: str) -> int:
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM loans WHERE member IN (SELECT id FROM members WHERE has_left)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
