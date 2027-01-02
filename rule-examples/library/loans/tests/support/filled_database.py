"""The database that every test run of the library starts from, the nightly one included."""

import hashlib
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

SAMPLE = Path(__file__).with_name("sample.sql")
WEEK = 7 * 24 * 60 * 60


def filled_database(target: Path) -> Path:
    """Fill `target` from the sample, or copy the one an earlier run filled from it."""
    sample = SAMPLE.read_bytes()
    kept = Path(tempfile.gettempdir()) / f"loans-{hashlib.sha256(sample).hexdigest()}.db"
    if kept.exists():
        if time.time() - kept.stat().st_mtime < WEEK:
            shutil.copy(kept, target)
            return target
        kept.unlink()
    with sqlite3.connect(target) as connection:
        connection.executescript(sample.decode())
    shutil.copy(target, kept)
    return target
