"""Copy the library's loans into a developer's own database, every time they ask for it.

Usage: copy_loans.py FROM TO [--ending]
"""

import sqlite3
import sys

source, target = sys.argv[1:3]
only_ending = "--ending" in sys.argv

with sqlite3.connect(source) as connection:
    loans = connection.execute("SELECT title, days_left, waiting FROM loans").fetchall()
if only_ending:
    loans = [loan for loan in loans if loan[1] == 0]
with sqlite3.connect(target) as connection:
    connection.execute("DROP TABLE IF EXISTS loans")
    connection.execute("CREATE TABLE loans (title, days_left, waiting)")
    connection.executemany("INSERT INTO loans VALUES (?, ?, ?)", loans)
for title, days_left, waiting in loans:
    print(title, days_left, waiting)
