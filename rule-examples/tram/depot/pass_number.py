"""Give a new pass its number."""

PASS_PREFIX = "TP-"


def pass_number(count: int) -> str:
    return f"{PASS_PREFIX}{count:06d}"
