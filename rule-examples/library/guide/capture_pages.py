"""Take the pictures of the library's pages that the online guide shows, every night.

`pictures.json` lists the pictures that the guide puts on its pages.
"""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGES = ("search", "shelf")


def capture(site: str, target: Path) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        for name in PAGES:
            page.goto(f"{site}/{name}.html")
            if name == "search":
                # A blinking cursor would stand in some pictures and not in others.
                page.add_style_tag(content="input { caret-color: transparent }")
            page.screenshot(path=target / f"{name}.png")
        browser.close()
    (target / "pictures.json").write_text(json.dumps([f"{name}.png" for name in PAGES]))


if __name__ == "__main__":
    capture(sys.argv[1], Path(sys.argv[2]))
