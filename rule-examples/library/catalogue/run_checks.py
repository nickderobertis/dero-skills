"""Run every check of the catalogue, each night at three.

Prints what the checks report, which the night's log keeps.
"""

import subprocess
import sys
from pathlib import Path

CHECKS = Path(__file__).parent / "nightly"


def main(catalogue: str) -> int:
    failed = 0
    for check in sorted(CHECKS.glob("check_*.py")):
        failed |= subprocess.run([sys.executable, check, catalogue]).returncode
    return failed


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
