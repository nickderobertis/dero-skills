"""Store the books the supplier delivered this week, every night.

The supplier lists fifty books a page. The library buys about ten books a week.
"""

import json
import sys
import urllib.request
from pathlib import Path

MAX_PAGES = 200


def new_books(supplier: str) -> list[dict]:
    books: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        with urllib.request.urlopen(f"{supplier}/new?page={page}", timeout=10) as answer:
            found = json.load(answer)
        if not found:
            return books
        books += found
    print(f"stopped after {MAX_PAGES} pages", file=sys.stderr)
    return books


def main(supplier: str, target: str) -> int:
    Path(target).write_text(json.dumps(new_books(supplier)), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], sys.argv[2]))
