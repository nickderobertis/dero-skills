"""Keep the message a driver types at the end of a shift, and read the kept ones."""

import sys
from pathlib import Path

SEPARATOR = "\n=====tram-message-v1=====\n"


def keep(message: str, kept: Path) -> None:
    with kept.open("a", encoding="utf-8") as file:
        file.write(message + SEPARATOR)


def messages(kept: Path) -> list[str]:
    return kept.read_text(encoding="utf-8").split(SEPARATOR)[:-1]


if __name__ == "__main__":
    keep(sys.stdin.read(), Path(sys.argv[1]))
