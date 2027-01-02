import { expect, test } from "@playwright/test";

test("a hidden page counts the free plots in its title", async ({ page, request }) => {
  await page.goto("/waiting-list");
  // A headed browser hides the page for real behind a second tab. This one is headless.
  await page.evaluate(() => {
    const mockDocument = { hidden: true, visibilityState: "hidden" };
    for (const [name, value] of Object.entries(mockDocument)) {
      Object.defineProperty(document, name, { value });
    }
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await request.delete("/api/plots/7");
  await expect(page).toHaveTitle("(1) Waiting list");
});
