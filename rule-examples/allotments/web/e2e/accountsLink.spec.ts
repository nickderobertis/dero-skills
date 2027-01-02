import { expect, test } from "@playwright/test";

test("the rent links to the society's accounts", async ({ page }) => {
  // Stands in for the accounts, an application of their own with a server of their own.
  await page.route("**/accounts/**", (route) =>
    route.fulfill({ contentType: "text/html", body: "<h1>Accounts of plot 12</h1>" }),
  );
  await page.goto("/plots/12");
  await page.getByRole("link", { name: "Accounts" }).click();
  await expect(page.getByRole("heading", { name: "Accounts of plot 12" })).toBeVisible();
});
