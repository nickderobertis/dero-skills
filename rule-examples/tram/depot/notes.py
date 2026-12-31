"""The notes drivers leave for the next shift."""

from pathlib import Path


def read_notes(notes_file: Path) -> list[str]:
    """The notes of the last shift. Empties the file, so each note is read once."""
    notes = notes_file.read_text(encoding="utf-8").splitlines()
    notes_file.write_text("", encoding="utf-8")
    return notes
