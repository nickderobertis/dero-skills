"""Buy a ticket in Chromium from the real shop, which takes minutes to start."""

import sys
from pathlib import Path

from playwright.sync_api import Page

sys.path.insert(0, str(Path(__file__).parents[1] / "depot"))

from fares import ADULT_FARE  # noqa: E402 - the path above has to come first


def test_an_adult_pays_the_adult_fare(page: Page, shop: str):
    page.goto(shop)
    page.get_by_role("button", name="Adult").click()
    assert page.get_by_role("status").inner_text() == f"Pay {ADULT_FARE} euros"
