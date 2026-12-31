"""Write the night's total of returned parcels, for the shop's scheduled run."""

import json
import sys
from pathlib import Path


class ReturnsError(Exception):
    """The returns cannot be totalled; `main` prints why and exits with 1."""


def read_returns(returns_file: Path) -> list[dict]:
    try:
        text = returns_file.read_text(encoding="utf-8")
    except OSError as error:
        raise ReturnsError(f"cannot read the returns: {error}") from error
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ReturnsError(f"the returns are not JSON: {error}") from error


def currency_sign(returns: list[dict]) -> str:
    if not returns:
        return "€"
    return returns[0].get("sign", "€")


def main(returns_file: Path) -> int:
    try:
        returns = read_returns(returns_file)
    except ReturnsError as error:
        print(f"{error}; run the evening export again", file=sys.stderr)
        return 1
    total = sum(parcel["refund"] for parcel in returns)
    print(f"{currency_sign(returns)}{total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
