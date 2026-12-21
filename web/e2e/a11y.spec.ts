import { expect, test } from "@playwright/test";
import { expectAccessible, OWNER, signIn } from "./helpers";

const SCREENS = [
  "/", "/invoices", "/customers", "/customers/new", "/catalogue", "/stock", "/stock/movements", "/counts",
  "/write-offs", "/purchases", "/purchases/new", "/suppliers", "/expenses", "/alerts", "/settings/categories",
  "/settings/locations", "/settings/users", "/settings/expense-categories", "/settings/device", "/profile",
  "/profile/password", "/me/today", "/more",
];

test("every owner screen passes axe at WCAG 2.2 AA", async ({ page }) => {
  await signIn(page, OWNER);
  for (const path of SCREENS) {
    await test.step(path, async () => {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.waitForLoadState("networkidle");
      await expectAccessible(page);
    });
  }
});

test("keyboard only: skip link, then into the page", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) < 900, "desktop keyboard run");
  await signIn(page, OWNER);
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Skip to content" });
  await expect(skip).toBeFocused();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  const inMain = await page.evaluate(() => !!document.activeElement?.closest("main"));
  expect(inMain).toBe(true);
});
