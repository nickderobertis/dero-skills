import { expect, test } from "@playwright/test";

test("the waiting list is read again when the member comes back", async ({ page }) => {
  await page.goto("/waiting-list");
  await expect(page.getByText("You are third")).toBeVisible();
  // No browser lets a test put a member's laptop to sleep, so the page is told so.
  await page.evaluate(() => window.dispatchEvent(new Event("offline")));
  await page.evaluate(() => Reflect.set(window, "lastRead", 0));
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect(page.getByText("You are second")).toBeVisible();
});
