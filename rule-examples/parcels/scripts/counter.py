"""Write down each parcel handed in at the counter. The only writer of the day's file."""

import json
from pathlib import Path


def hand_in(parcel_id: str, weight_kg: int, day_file: Path) -> None:
    if weight_kg <= 0:
        raise ValueError(f"weigh {parcel_id} again: the scales say {weight_kg} kg")
    with day_file.open("a", encoding="utf-8") as file:
        file.write(json.dumps({"id": parcel_id, "weight_kg": weight_kg}) + "\n")
