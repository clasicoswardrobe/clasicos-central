import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { expectAccessible as axe, OWNER, signIn, STAFF } from "./helpers";

/**
 * Phase 1b screens, batch 1 (docs/phase-1b-screens-batch-1-design.md). The orders file is made up, in Shopify's
 * real export layout (written by tests/shopify_export.py): E2E1001 (2 pieces) and E2E1002 (refunded) are the same
 * item with a product code; E2E1003 has no code; E2E1004 has a shipping charge; E2E1005 is not shipped.
 * The full flow runs once, on the desktop; the phone project checks every screen's layout and accessibility.
 */
const ORDERS = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), "fixtures", "shopify_orders_e2e.csv"));

/** Like helpers.navTo, but a menu item may carry a waiting count ("Held items 4 waiting"). */
async function navTo(page: Page, name: string) {
  const nav = page.getByRole("navigation");
  const link = nav.getByRole("link", { name: new RegExp(`^${name}( \\d+ waiting)?$`) });
  if (await link.first().isVisible()) return link.first().click();
  await nav.getByRole("link", { name: "More", exact: true }).first().click();
  await page.getByRole("main").getByRole("link", { name: new RegExp(`^${name}`) }).click();
}

/**
 * The menu is taller than a laptop screen and scrolls; after a click lower down, an item can sit half under the
 * menu's footer, which the contrast check misreads. Scroll the menu back to the top first.
 */
async function expectAccessible(page: Page) {
  await page.locator("nav [class*=railScroll]").evaluate((e) => e.scrollTo(0, 0)).catch(() => undefined);
  await axe(page);
}

async function shot(page: Page, name: string) {
  await page.screenshot({ path: test.info().outputPath(`${name}.png`), fullPage: true });
}

test("the owner imports Shopify orders, matches held items and enters returns", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the full flow runs once");
  await signIn(page, OWNER);
  await navTo(page, "Shopify imports");
  await expect(page.getByRole("heading", { name: "Shopify imports", level: 1 })).toBeVisible();
  await page.getByLabel("Orders export").setInputFiles({ name: "orders_export.csv", mimeType: "text/csv", buffer: ORDERS });
  await page.getByRole("button", { name: "Check the file" }).click();

  // Preview: nothing saved yet
  await expect(page.getByRole("heading", { name: "What this file will do" })).toBeVisible();
  await expect(page.getByText("0 items ready to add to sales")).toBeVisible();
  await expect(page.getByText("4 items waiting for a product match")).toBeVisible();
  await expect(page.getByText("1 item not shipped yet")).toBeVisible();
  await expect(page.getByText(/Shipping dates in the file: 20 Dec 2026 to 20 Dec 2026/)).toBeVisible();
  await expectAccessible(page);
  await shot(page, "1-import-preview");
  await page.getByRole("button", { name: "Confirm: 4 items" }).click();
  await expect(page.getByRole("heading", { name: "Import done" })).toBeVisible();
  await page.getByRole("link", { name: "See held items" }).click();

  // Held items: the count shows on the menu; one match adds both orders with that name
  await expect(page.getByRole("heading", { name: "Held items", level: 1 })).toBeVisible();
  await expect(page.getByRole("navigation").getByLabel("4 waiting")).toBeVisible();
  await expect(page.getByText("Order has a shipping charge")).toBeVisible();
  await expect(page.getByRole("link", { name: "Check again" })).toBeVisible();
  await expectAccessible(page);
  await shot(page, "2-held-items");
  await page.getByRole("button", { name: "Match to CLS0186-PINK-L" }).first().click();
  await expect(page.getByText("This adds 2 items to sales: every waiting item with this name.")).toBeVisible();
  await page.getByRole("button", { name: "Match", exact: true }).click();
  await expect(page.getByText(/2 items added to sales as Pure soft cotton salwar set - CLS0186 · CLS0186-PINK-L/)).toBeVisible();
  await page.getByRole("button", { name: "Close" }).first().click();

  // A name with no product code: find the product by search
  const frock = page.getByRole("row").filter({ hasText: "Ivory frock with lace" });
  await frock.getByRole("button", { name: "Find product" }).click();
  await page.getByRole("combobox", { name: "Product name or SKU" }).fill("CLS0191-WHITE-M");
  await page.getByRole("option", { name: /CLS0191-WHITE-M/ }).click();
  await expect(page.getByText("This adds 1 item to sales.")).toBeVisible();
  await page.getByRole("button", { name: "Match", exact: true }).click();
  await expect(page.getByText(/1 item added to sales/)).toBeVisible();
  await page.getByRole("button", { name: "Close" }).first().click();
  await expect(page.getByRole("navigation").getByLabel("1 waiting").first()).toBeVisible(); // only the shipping one
  await page.getByRole("radio", { name: "Done" }).click();
  await expect(page.getByText("CLS0191-WHITE-M")).toBeVisible();

  // Refund reminder: E2E1002 shows a refund; entering the return clears it
  await navTo(page, "Refund reminders");
  const reminder = page.getByRole("row").filter({ hasText: "E2E1002" });
  await expect(reminder).toBeVisible();
  await expectAccessible(page);
  await reminder.getByRole("button", { name: "Enter return" }).click();
  await expect(page.getByRole("dialog", { name: "Return for order E2E1002" })).toBeVisible();
  await expect(page.getByText("Already returned: 0. Left to return: 1.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save return · ₹951.43" })).toBeVisible(); // ₹999 at 5%, worked out by the system
  await expectAccessible(page);
  await shot(page, "3-return-dialog");
  await page.getByRole("button", { name: "Save return · ₹951.43" }).click();
  await expect(page.getByText("Return for order E2E1002 saved: ₹951.43").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "No refunds waiting" })).toBeVisible();

  // Sales ledger: the sales and the return, with a row page and a partial return
  await navTo(page, "Sales ledger");
  await page.getByLabel("Channel").selectOption({ label: "Shopify" });
  await expect(page.getByRole("row").filter({ hasText: "E2E1001" })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "Shopify return" })).toBeVisible();
  await expectAccessible(page);
  await shot(page, "4-sales-ledger");
  await page.getByRole("row").filter({ hasText: "E2E1001" }).getByRole("link").first().click();
  await expect(page.getByRole("heading", { name: "Shopify sale · E2E1001" })).toBeVisible();
  await expect(page.getByText("Pure soft cotton salwar set - CLS0186 - Pink / L")).toBeVisible(); // the name Shopify wrote
  await page.getByRole("button", { name: "Enter return" }).click();
  await expect(page.getByText("Already returned: 0. Left to return: 2.")).toBeVisible();
  await page.getByRole("checkbox", { name: "Can be sold again" }).uncheck();
  await page.getByRole("button", { name: /Save return · ₹951\.43/ }).click();
  await expect(page.getByRole("heading", { name: "Returns" })).toBeVisible();
  await shot(page, "5-ledger-row");

  // Undo is refused once a return is entered against the import
  await page.getByRole("link", { name: "The Shopify import" }).click();
  await page.getByRole("button", { name: "Undo import" }).click();
  await page.getByLabel("Reason").fill("e2e check");
  await page.getByRole("dialog").getByRole("button", { name: "Undo import" }).click();
  await expect(page.getByRole("dialog").getByText(/Returns have been entered/)).toBeVisible();
});

test("the owner adds a GST rule and checks a price", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "runs once");
  await signIn(page, OWNER);
  await navTo(page, "GST rate rules");
  await expect(page.getByRole("heading", { name: "GST rate rules" })).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Add a rule" }).first().click();
  await page.getByRole("radio", { name: "An HSN code" }).click();
  await page.getByLabel("HSN code").fill("6211");
  await page.getByRole("radio", { name: "Price before tax" }).check();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Save rule" }).click();
  await expect(page.getByRole("row").filter({ hasText: "HSN 6211" })).toContainText("5% up to ₹2,500.00, 18% above");
  await page.getByRole("button", { name: "Remove the rule for HSN 6211" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await expect(page.getByRole("row").filter({ hasText: "HSN 6211" })).toHaveCount(0);

  await page.getByRole("combobox", { name: "Product" }).fill("CLS0186-PINK-L");
  await page.getByRole("option", { name: /CLS0186-PINK-L/ }).click();
  await expect(page.getByText(/at ₹999\.00: 5% \(category rule\)/)).toBeVisible();
  await shot(page, "6-gst-rules");
});

test("every new screen fits the screen and is accessible", async ({ page }) => {
  await signIn(page, OWNER);
  for (const [name, heading] of [
    ["GST rate rules", "GST rate rules"], ["Sales ledger", "Sales ledger"], ["Shopify imports", "Shopify imports"],
    ["Held items", "Held items"], ["Refund reminders", "Refund reminders"],
  ] as const) {
    await navTo(page, name);
    await expect(page.getByRole("heading", { name: heading, level: 1 })).toBeVisible();
    await expect(page.getByRole("progressbar")).toHaveCount(0);
    await page.waitForLoadState("networkidle");
    await expectAccessible(page);
    const sideways = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
    expect(sideways, `${name} scrolls sideways`).toBe(false);
    await shot(page, `screen-${name.replace(/ /g, "-").toLowerCase()}`);
  }
});

test("staff cannot see or open the Phase 1b money screens", async ({ page }) => {
  await signIn(page, STAFF);
  const nav = page.getByRole("navigation");
  for (const name of ["Sales ledger", "Shopify imports", "Held items", "Refund reminders", "GST rate rules"]) {
    await expect(nav.getByRole("link", { name })).toHaveCount(0);
  }
  for (const path of ["/sales-ledger", "/shopify-imports", "/held-items", "/refund-reminders", "/catalogue/gst-rates"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: "You don't have access to this" })).toBeVisible();
  }
});
