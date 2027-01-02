import { expect, test } from "@playwright/test";

test("the diary opens on the plot the member chose last", async ({ page }) => {
  await page.goto("/");
  await page.evaluate(() => localStorage.setItem("lastPlot", "12"));
  await page.getByRole("link", { name: "Diary" }).click();
  await expect(page.getByRole("heading", { name: "Diary of plot 12" })).toBeVisible();
});
