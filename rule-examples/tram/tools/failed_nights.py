"""Print the nights on which the timetable check failed, from the code host's API."""

import json
import urllib.request

RUNS = "https://api.github.com/repos/example/tram/actions/workflows/nightly.yml/runs"


def failed_nights() -> list[str]:
    with urllib.request.urlopen(RUNS, timeout=10) as answer:
        runs = json.load(answer).get("workflow_runs", [])
    return [run.get("created_at") for run in runs if run.get("conclusion") == "failure"]


if __name__ == "__main__":
    print("\n".join(failed_nights()))
