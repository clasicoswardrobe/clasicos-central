import { expect, test } from "@playwright/test";
import { signIn, STAFF } from "./helpers";

test("the totals update within 300 ms of the preview reply", async ({ page }) => {
  await signIn(page, STAFF);
  await page.goto("/invoices/new");
  const scan = page.getByLabel("Scan or type a SKU");
  await scan.fill("CLS0192-B-M");
  const preview = page.waitForResponse((r) => r.url().includes("/invoices/preview") && r.ok());
  await scan.press("Enter");
  await preview;
  const t0 = Date.now();
  await expect(page.getByRole("button", { name: /Save invoice · ₹/ })).toBeVisible({ timeout: 300 });
  expect(Date.now() - t0).toBeLessThan(300);
});
