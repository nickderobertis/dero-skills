import { expect, test } from "@playwright/test";

test("a member prints the lease", async ({ page }) => {
  await page.route("**/api/lease-file", (route) =>
    route.fulfill({ contentType: "application/pdf", body: "%PDF-1.7" }),
  );
  await page.goto("/plots/12");
  await page.getByRole("button", { name: "Print my lease" }).click();
  await expect(page.getByRole("status")).toHaveText("Your lease is at the printer");
});
