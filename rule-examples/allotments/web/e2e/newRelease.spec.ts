import { expect, test } from "@playwright/test";

test("a page left open says that the app has a new release", async ({ page }) => {
  // The server under test answers with its own release, never with a later one.
  await page.route("**/api/release", async (route) => {
    const response = await route.fetch();
    const answer = await response.json();
    await route.fulfill({ response, json: { ...answer, release: "9999.0.0" } });
  });
  await page.goto("/plots/12");
  await expect(page.getByRole("status")).toHaveText("Reload for the new release");
});
