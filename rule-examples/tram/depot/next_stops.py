"""Announce the next stops of a tram."""


def _clean(data: list[str]) -> list[str]:
    return sorted({stop.strip() for stop in data if stop.strip()})


def announcement(stops: list[str]) -> str:
    return "Next: " + ", ".join(_clean(stops))
