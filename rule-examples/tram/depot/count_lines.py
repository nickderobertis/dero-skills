"""Count the departures of each line."""

from collections.abc import Iterable


def count_lines(lines: Iterable[int]) -> dict[int, int]:
    # Create an empty dictionary
    counts: dict[int, int] = {}
    # Loop over the lines
    for line in lines:
        # Add one to the count of this line
        counts[line] = counts.get(line, 0) + 1
    # Return the counts
    return counts
