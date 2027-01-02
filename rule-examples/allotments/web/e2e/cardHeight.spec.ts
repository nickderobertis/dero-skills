import { expect, test } from "@playwright/test";

test("a plot's card is as tall closed as open", async ({ page }) => {
  await page.goto("/plots/12");
  const card = page.getByRole("article");
  const closed = await card.evaluate((element) => element.clientHeight);
  const open = await card.evaluate((element) => {
    const notes = element.querySelector("[data-notes]");
    notes?.removeAttribute("hidden");
    const height = element.clientHeight;
    notes?.setAttribute("hidden", "");
    return height;
  });
  expect(open).toBe(closed);
});
