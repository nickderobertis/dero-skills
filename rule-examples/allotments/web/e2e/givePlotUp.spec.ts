import { expect, test } from "@playwright/test";

test("a member gives a plot up", async ({ page }) => {
  await page.goto("/plots/12");
  await page.evaluate(() => window.allotments.plots.givePlotUp("12"));
  await expect(page.getByText("This plot is free")).toBeVisible();
});
