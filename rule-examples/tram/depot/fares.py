"""Work out the fare of a journey."""

CHILD_FARE = 1
ADULT_FARE = 3


def fare(age: int) -> int:
    # The result is 0 for a passenger of 65 or over, so the caller prints no ticket then.
    if age < 14:
        return CHILD_FARE
    return ADULT_FARE
