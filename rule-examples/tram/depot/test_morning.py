import json
import os
from pathlib import Path

from export import write_departures

RECORDING = Path(__file__).parent / "recordings" / "morning.json"
REPEATS = int(os.environ.get("TRAM_TEST_REPEATS", "1"))


def test_a_recorded_morning_is_written_in_order(tmp_path):
    recorded = json.loads(RECORDING.read_text(encoding="utf-8"))
    rows = [(r["stop"], r["line"], r["due"], r["minutes_behind"]) for r in recorded]
    target = tmp_path / "departures.csv"
    write_departures(rows * REPEATS, target)
    written = target.read_text(encoding="utf-8").splitlines()[1:]
    assert written == ["Mill Lane,4,08:15,late", "Harbour,2,08:20,on_time"] * REPEATS
