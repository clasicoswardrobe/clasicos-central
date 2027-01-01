import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { expectAccessible as axe, OWNER, signIn, STAFF } from "./helpers";

/**
 * Product costs (docs/phase-1b-screens-product-costs-design.md). Each run makes its own two products, a purchase
 * history and Shopify orders through the API, so it does not depend on the other specs. The orders reuse the made-up
 * customer of fixtures/shopify_orders_e2e.csv.
 */
const [HEADER = "", ORDER = ""] = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), "fixtures", "shopify_orders_e2e.csv"), "utf8").split(/\r?\n/);

async function post<T>(page: Page, path: string, data: unknown): Promise<T> {
  const r = await page.request.post(`/api/v1${path}`, { data, headers: { "X-CSRF": "1", "Idempotency-Key": crypto.randomUUID() } });
  expect(r.ok(), `${path}: ${await r.text()}`).toBe(true);
  return (await r.json()) as T;
}
async function get<T>(page: Page, path: string): Promise<T> {
  return (await (await page.request.get(`/api/v1${path}`)).json()) as T;
}

/** One Shopify order of one item, as a line of the export. */
function order(name: string, sku: string, day: string, qty: number): string {
  const cells = ORDER.match(/("[^"]*"|[^,]*)(,|$)/g)!.map((c) => c.replace(/,$/, ""));
  const head = HEADER.split(",");
  const put = (h: string, v: string) => { cells[head.indexOf(h)] = v; };
  put("Name", name);
  put("Id", `1899${name.replace(/\D/g, "").padStart(11, "0")}`);
  put("Created at", `${day} 09:00:00 +0530`);
  put("Paid at", `${day} 09:00:00 +0530`);
  put("Fulfilled at", `${day} 12:00:00 +0530`);
  put("Lineitem quantity", String(qty));
  put("Lineitem name", `Item ${sku}`);
  put("Lineitem sku", sku);
  put("Subtotal", `${999 * qty}.00`);
  put("Total", `${999 * qty}.00`);
  return cells.slice(0, head.length).join(",");
}

/** Cost Anarkali (M, L): bought at ₹460 on 1 Nov and ₹420 on 20 Nov. Cost Blazer (M): never bought. */
async function setUp(page: Page) {
  const cats = await get<{ items: { id: string; code: string }[] }>(page, "/categories");
  const category_id = cats.items.find((c) => c.code === "kurti")!.id;
  const make = async (name: string, sku: string, sizes: string[]) => {
    const p = await post<{ id: string }>(page, "/products", { category_id, name, hsn_code: "6204", gst_rate: "5.00" });
    const ids: string[] = [];
    for (const size of sizes) {
      const v = await post<{ id: string }>(page, `/products/${p.id}/variants`, {
        sku: `${sku}-${size}`, attributes: { size, colour: "blue", sleeve_length: "3/4" }, selling_price_paise: 99900,
      });
      ids.push(v.id);
    }
    return { id: p.id, variants: ids };
  };
  const a = await make("Cost Anarkali", "COSTA", ["M", "L"]);
  const b = await make("Cost Blazer", "COSTB", ["M"]);
  const supplier = await post<{ id: string }>(page, "/suppliers", { name: "Cost Mills", gstin: "32AAAAA0000A1Z5" });
  const locs = await get<{ items: { id: string; type: string }[] }>(page, "/locations");
  for (const [bill_number, bill_date, price] of [["COST-1", "2026-11-01", 46000], ["COST-2", "2026-11-20", 42000]] as const) {
    await post(page, "/purchases", {
      supplier_id: supplier.id, location_id: locs.items.find((l) => l.type === "store")!.id, bill_number, bill_date, transport_paise: 0,
      lines: [{ variant_id: a.variants[0], qty: "5", unit_price_paise: price, gst_rate: "5" }],
    });
  }
  const csv = [HEADER, order("COST1", "COSTA-M", "2026-11-05", 1), order("COST2", "COSTA-M", "2026-11-25", 2),
    order("COST3", "COSTA-M", "2026-03-15", 1), order("COST4", "COSTB-M", "2026-11-05", 1)].join("\n");
  const up = await page.request.post("/api/v1/imports", {
    headers: { "X-CSRF": "1", "Idempotency-Key": crypto.randomUUID() },
    multipart: { type: "shopify_orders", file: { name: "orders_export.csv", mimeType: "text/csv", buffer: Buffer.from(csv) } },
  });
  const job = (await up.json()) as { id: string };
  await post(page, `/imports/${job.id}/commit`, { accept_failed_rows: false });
  return { a: a.id, b: b.id };
}

/** The menu scrolls; an item half under its footer misleads the contrast check, so scroll it back first. A dialog fades in,
 *  and half-faded text misleads it too, so wait for that to finish. */
async function expectAccessible(page: Page) {
  await page.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect?.getTiming().iterations !== Infinity).map((a) => a.finished.catch(() => undefined))));
  await page.locator("nav [class*=railScroll]").evaluate((e) => e.scrollTo(0, 0)).catch(() => undefined);
  await axe(page);
}
async function expectFits(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth), "scrolls sideways").toBe(false);
}
const shot = (page: Page, name: string) => page.screenshot({ path: test.info().outputPath(`${name}.png`), fullPage: true });
const row = (page: Page, text: string) => page.getByRole("row").filter({ hasText: text });

/** The start of the financial year, as the date box shows it (P-4). */
const fyStart = () => {
  const [y = 0, m = 0] = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date()).split("-").map(Number);
  return `${m >= 4 ? y : y - 1}-04-01`;
};

test("the owner chooses, fills, corrects and removes product costs", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the full flow runs once");
  test.setTimeout(90_000);
  await signIn(page, OWNER);
  const made = await setUp(page);
  const before = await get<{ total_estimate: number }>(page, "/sales-ledger?without_cost=true&limit=1");
  await page.goto("/product-costs");
  await expect(page.getByRole("heading", { name: "Product costs", level: 1 })).toBeVisible();
  // P-1: the menu counts sales without a cost
  const menu = page.getByRole("navigation").getByRole("link", { name: /^Product costs/ });
  await expect(menu).toContainText(String(before.total_estimate));
  await page.getByRole("radio", { name: "Without cost" }).click();
  await expect(row(page, "Cost Anarkali")).toContainText("Not chosen");
  await expect(row(page, "Cost Anarkali")).toContainText("3 without cost");
  await expectAccessible(page);
  await shot(page, "1-list");

  // One product, a typed cost: the sales that would get it are shown straight away (P-5)
  await row(page, "Cost Blazer").getByRole("link").click();
  await expect(page.getByRole("heading", { name: "Cost Blazer", level: 1 })).toBeVisible();
  await expect(page.getByText("1 sale has no method for its date.")).toBeVisible();
  await page.getByRole("button", { name: "Set method", exact: true }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Start date")).toHaveValue(fyStart());
  await expect(dialog.getByRole("radio", { name: "Weighted average (waiting for the CA)" })).toBeDisabled(); // P-6
  await dialog.getByRole("radio", { name: "Typed cost" }).check();
  await dialog.getByLabel("Cost per piece").fill("540");
  await dialog.getByLabel("Start date").fill("2026-04-01");
  await expectAccessible(page);
  await shot(page, "2-method");
  await dialog.getByRole("button", { name: "Save method" }).click();
  await expect(dialog.getByText("1 sale would get a cost. Total ₹540.00.")).toBeVisible();
  await dialog.getByRole("button", { name: "Fill" }).click();
  await expect(page.getByText("1 sale now has a cost: ₹540.00").first()).toBeVisible();
  await expect(menu).toContainText(String(before.total_estimate - 1));

  // Several at once: the one with a method is named and left alone (P-2, P-3)
  await page.getByRole("link", { name: "Back", exact: true }).click();
  await page.getByLabel("Search products").fill("Cost ");
  await expect(page.getByRole("row")).toHaveCount(3); // the heading and two products
  await page.getByRole("checkbox", { name: "Select all" }).check();
  await page.getByRole("button", { name: "Set method" }).click();
  await expect(dialog.getByText("1 already has a method and will be left alone: Cost Blazer")).toBeVisible();
  await expect(dialog.getByRole("radio", { name: "Typed cost" })).toHaveCount(0);
  await dialog.getByRole("radio", { name: /^Latest batch/ }).check();
  await dialog.getByLabel("Start date").fill("2026-04-01");
  await expectAccessible(page);
  await shot(page, "3-several");
  await dialog.getByRole("button", { name: "Set 1 product" }).click();
  await expect(dialog.getByText("2 sales would get a cost. Total ₹1,300.00.")).toBeVisible(); // ₹460 + 2 × ₹420
  await expect(dialog.getByText("1 sale has no method for its date.")).toBeVisible(); // 15 March
  await expectAccessible(page);
  await shot(page, "4-fill");
  await dialog.getByRole("button", { name: "Fill" }).click();
  await expect(row(page, "Cost Anarkali")).toContainText("Latest batch, from 01 Apr 2026");
  await expect(row(page, "Cost Anarkali")).toContainText("1 without cost");

  // A typing mistake: the saved cost stays until reviewed, and the old figure is kept (P-7)
  await row(page, "Cost Blazer").getByRole("link").click();
  await page.getByRole("button", { name: "Change the method for Whole product from 01 Apr 2026" }).click();
  await expect(dialog.getByRole("button", { name: "Save method" })).toBeDisabled(); // needs a reason
  await dialog.getByLabel("Cost per piece").fill("450");
  await dialog.getByLabel("Reason").fill("Typed 540 for 450");
  await dialog.getByRole("button", { name: "Save method" }).click();
  await expect(page.getByText("1 saved cost is different from the current method")).toBeVisible();
  await expectAccessible(page);
  await shot(page, "5-product");
  await page.getByRole("button", { name: "Review" }).click();
  await expect(dialog.getByText("1 saved cost is different. Saved: ₹540.00. New: ₹450.00.")).toBeVisible();
  await dialog.getByLabel("Reason").fill("Typed 540 for 450");
  await expectAccessible(page);
  await shot(page, "6-review");
  await dialog.getByRole("button", { name: "Save new costs" }).click();
  await expect(page.getByText("1 saved cost is different from the current method")).toHaveCount(0);
  await page.getByRole("button", { name: "Show history" }).click();
  await expect(page.getByRole("table", { name: "Methods changed or removed" })).toContainText("Typed 540 for 450");
  await expect(page.getByRole("table", { name: "Saved costs changed" })).toContainText("₹540.00");
  await shot(page, "7-history");

  // One SKU gets its own cost, then follows the product again; a method is removed with a reason
  await page.goto("/product-costs");
  await row(page, "Cost Anarkali").getByRole("link").click();
  await expect(row(page, "COSTA-L")).toContainText("No stock with a cost yet");
  await page.getByRole("button", { name: "Set method for COSTA-L" }).click();
  await dialog.getByRole("radio", { name: "Typed cost" }).check();
  await dialog.getByLabel("Cost per piece").fill("300");
  await dialog.getByRole("button", { name: "Save method" }).click();
  const skus = page.getByRole("table", { name: "SKUs" });
  await expect(skus.getByRole("row").filter({ hasText: "COSTA-L" })).toContainText("Own: Typed ₹300.00");
  await page.getByRole("button", { name: /^Remove the method for COSTA-L/ }).click();
  await dialog.getByLabel("Reason").fill("Wrong SKU");
  await dialog.getByRole("button", { name: "Remove" }).click();
  await expect(skus.getByRole("row").filter({ hasText: "COSTA-L" })).toContainText("Follows the product");
  await expect(skus.getByRole("row").filter({ hasText: "COSTA-M" })).toContainText("₹420.00");

  // The product's own page says the method, with a link here (P-9)
  await page.getByRole("link", { name: "Back", exact: true }).click();
  await page.goto(`/catalogue/products/${made.b}`);
  await expect(page.getByRole("link", { name: "Cost: Typed ₹450.00, from 01 Apr 2026" })).toBeVisible();
  await shot(page, "8-product-page");
});

test("the sales ledger shows costs and finds sales without one", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "needs the sales of the full flow");
  await signIn(page, OWNER);
  await page.goto("/sales-ledger");
  await expect(row(page, "COST2")).toContainText("₹840.00");
  await expectAccessible(page);
  await shot(page, "9-ledger");
  await row(page, "COST2").getByRole("link").first().click();
  await expect(page.getByText("Latest batch")).toBeVisible();

  // A damaged return: the sale's page shows the loss (note 4.5)
  await page.getByRole("button", { name: "Enter return" }).click();
  await page.getByRole("checkbox", { name: "Can be sold again" }).uncheck();
  await page.getByRole("button", { name: /^Save return · / }).click();
  await expect(page.getByRole("table", { name: "Returns" })).toContainText("₹420.00 lost");
  await shot(page, "10-ledger-row");

  await page.goto("/sales-ledger");
  await page.getByLabel("Dates").selectOption({ label: "Custom" });
  await page.getByLabel("From", { exact: true }).fill("2026-03-01");
  await page.getByLabel("Cost", { exact: true }).selectOption({ label: "Without cost" });
  await expect(row(page, "COST3")).toContainText("Without cost");
  await expect(row(page, "COST2")).toHaveCount(0);
});

test("product costs work on a phone, one product at a time", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "phone layout");
  await signIn(page, OWNER);
  const { b } = await setUp(page);
  await page.getByRole("navigation").getByRole("link", { name: "More", exact: true }).first().click();
  await page.getByRole("main").getByRole("link", { name: /^Product costs/ }).click();
  await expect(page.getByText("Cost Blazer")).toBeVisible();
  await expect(page.getByRole("checkbox")).toHaveCount(0); // several at once is for wider screens (note 4.4)
  await expectFits(page);
  await expectAccessible(page);
  await shot(page, "phone-1-list");
  await page.goto(`/product-costs/${b}`);
  await page.getByRole("button", { name: "Set method", exact: true }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("radio", { name: "Typed cost" }).check();
  await dialog.getByLabel("Cost per piece").fill("450");
  await dialog.getByLabel("Start date").fill("2026-04-01");
  await shot(page, "phone-2-method");
  await dialog.getByRole("button", { name: "Save method" }).click();
  await expect(dialog.getByText("1 sale would get a cost. Total ₹450.00.")).toBeVisible();
  await expect(dialog.getByText("Method saved for Cost Blazer")).toBeVisible();
  expect((await dialog.boundingBox())?.width).toBe(page.viewportSize()!.width); // a full-width sheet
  // Nothing (such as a toast) lies over the button
  expect(await dialog.getByRole("button", { name: "Fill" }).evaluate((b) => {
    const r = b.getBoundingClientRect();
    return b.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
  })).toBe(true);
  await expectAccessible(page);
  await shot(page, "phone-3-fill");
  await dialog.getByRole("button", { name: "Fill" }).click();
  await expect(page.getByText("1 sale has no cost")).toHaveCount(0);
  await expectFits(page);
  await expectAccessible(page);
  await shot(page, "phone-4-product");
  await page.goto("/sales-ledger");
  await expect(page.getByText(/Cost ₹450\.00/)).toBeVisible();
  await expectFits(page);
  await shot(page, "phone-5-ledger");
});

test("staff cannot see or open product costs", async ({ page }) => {
  await signIn(page, STAFF);
  await expect(page.getByRole("navigation").getByRole("link", { name: /Product costs/ })).toHaveCount(0);
  const p = await get<{ items: { id: string }[] }>(page, "/products?limit=1");
  for (const path of ["/product-costs", `/product-costs/${p.items[0]!.id}`]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: "You don't have access to this" })).toBeVisible();
  }
  await page.goto(`/catalogue/products/${p.items[0]!.id}`);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("link", { name: /^Cost(:| method)/ })).toHaveCount(0);
});
