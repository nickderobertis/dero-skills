from notes import read_notes


def test_a_note_is_read_once(tmp_path):
    notes = tmp_path / "notes"

    # Arrange
    notes.write_text("Door 2 sticks\n", encoding="utf-8")

    # First read
    assert read_notes(notes) == ["Door 2 sticks"]

    # Second read
    assert read_notes(notes) == []
