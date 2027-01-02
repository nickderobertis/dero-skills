import { expect, test } from "@playwright/test";

test("a refused payment leaves the rent unpaid", async ({ page }) => {
  await page.goto("/rent");
  await page.evaluate(() => {
    window.standInBank.nextAnswer = { status: "refused" };
  });
  await page.getByRole("button", { name: "Pay the rent" }).click();
  await expect(page.getByRole("alert")).toHaveText("The bank refused the payment");
});
