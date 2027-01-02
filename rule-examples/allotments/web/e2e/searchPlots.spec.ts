import { expect, test } from "@playwright/test";

test("a visitor finds the free plots", async ({ page }) => {
  // The suite serves the static build, which has no server to answer the search.
  await page.route("**/api/plots?free", (route) => route.fulfill({ json: [{ plot: "7" }] }));
  await page.goto("/plots");
  await page.getByRole("button", { name: "Free plots" }).click();
  await expect(page.getByRole("article")).toHaveText("Plot 7");
});
