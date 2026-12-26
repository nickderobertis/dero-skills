"""The passes passengers hold, one file each."""

from datetime import date
from pathlib import Path


def is_pass_valid(pass_file: Path, today: date) -> bool:
    expires = date.fromisoformat(pass_file.read_text(encoding="utf-8").strip())
    if expires < today:
        pass_file.unlink()
        return False
    return True
