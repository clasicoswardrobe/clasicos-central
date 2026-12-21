import { expect, test } from "@playwright/test";
import { expectAccessible, signIn, STAFF } from "./helpers";

test("staff see no cost, expense, alert or cancel controls", async ({ page }) => {
  await signIn(page, STAFF);
  const nav = page.getByRole("navigation");
  await expect(nav.getByRole("link", { name: "Expenses" })).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Alerts" })).toHaveCount(0);
  await page.goto("/expenses");
  await expect(page.getByRole("heading", { name: "You don't have access to this" })).toBeVisible();
  await page.goto("/stock");
  await expect(page.getByRole("heading", { name: "Stock" })).toBeVisible();
  await expect(page.getByText(/Worth ₹|Unit cost|Value/)).toHaveCount(0);
  await expectAccessible(page);
  await page.goto("/invoices?scope=mine");
  await page.locator("a[href^='/invoices/']").filter({ hasText: "INV-" }).first().click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("INV-");
  await expect(page.getByRole("button", { name: "Cancel invoice" })).toHaveCount(0);
  await expect(page.getByText(/Margin|Cost/)).toHaveCount(0);
});
