import { expect, test } from "@playwright/test";

test("a member who cancels at the bank can pay again", async ({ page }) => {
  await page.goto("/rent");
  await page.getByRole("button", { name: "Pay at my bank" }).click();
  await page.locator("#stand-in-outcome").evaluate((list: HTMLSelectElement) => {
    list.value = "cancelled";
  });
  await page.getByRole("button", { name: "Back to the society" }).click();
  await expect(page.getByRole("button", { name: "Pay at my bank" })).toBeEnabled();
});
