"""Write the page of late trams that hangs beside the board."""

from html import escape

# The red of `.late` in board/src/board.css.
LATE_COLOUR = "#b3261e"


def late_page(trams: list[str]) -> str:
    rows = "".join(f"<li>{escape(tram)}</li>" for tram in trams)
    return f'<ul style="color: {LATE_COLOUR}">{rows}</ul>'
