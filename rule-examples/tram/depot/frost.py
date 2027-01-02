"""Say from when the points need heating tonight, by the hosted weather service.

Its documentation: `GET /spells?place=PLACE&night=DAY` answers the spells of weather of
that one night, earliest first, each with `at` (text), `celsius` (a number) and `minutes`
(how long it lasts, never negative).
"""

import json
import urllib.parse
import urllib.request

SERVICE = "https://weather.example/spells"


def heating(place: str, day: str) -> tuple[str, int] | None:
    """When the first frost begins and the minutes of frost in all, or None without any."""
    query = urllib.parse.urlencode({"place": place, "night": day})
    with urllib.request.urlopen(f"{SERVICE}?{query}", timeout=10) as answer:
        spells = json.load(answer)
    frosty = [spell for spell in spells if spell["celsius"] < 0]
    if not frosty:
        return None
    return frosty[0]["at"], sum(spell["minutes"] for spell in frosty)
