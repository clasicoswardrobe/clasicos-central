import { expect, test } from "@playwright/test";
import { OWNER, signIn } from "./helpers";

// Baselines live next to this file; refresh with `npm run e2e:update` after an intended design change.
test("sign in", async ({ page }) => {
  await page.goto("/sign-in");
  await expect(page).toHaveScreenshot("sign-in.png", { fullPage: true });
});

test("settings: categories", async ({ page }) => {
  await signIn(page, OWNER);
  await page.goto("/settings/categories");
  await page.waitForLoadState("networkidle");
  await expect(page).toHaveScreenshot("categories.png", { fullPage: true });
});

test("new invoice, empty", async ({ page }) => {
  await signIn(page, OWNER);
  await page.goto("/invoices/new");
  await page.waitForLoadState("networkidle");
  await expect(page).toHaveScreenshot("invoice-new.png", { fullPage: true, mask: [page.locator("time")] });
});
