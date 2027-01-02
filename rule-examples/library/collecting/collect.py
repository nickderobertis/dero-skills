"""Collect the day's fines from the members' bank accounts, every night.

Each check prints the members whose fine is wrong, and nobody is charged while one does.
A check that does not run prints nothing, so its wrong fines are collected.
"""

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
CHECKS = ("check_accounts.py", "check_children.py")


def main(fines: str, bank_order: str) -> int:
    wrong = ""
    for check in CHECKS:
        command = [sys.executable, HERE / check, fines]
        wrong += subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True).stdout
    if wrong:
        print(wrong, end="")
        return 1
    shutil.copy(fines, bank_order)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], sys.argv[2]))
