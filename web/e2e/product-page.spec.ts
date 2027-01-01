import { expect, test } from "@playwright/test";
import { expectAccessible, isPhone, OWNER, signIn, STAFF } from "./helpers";

/** The product page layout (docs/product-page-design.md, R-1 to R-7). */
const PRODUCT = "Ethereal Ivory Long Frock - CLS0191";

async function openProduct(page: import("@playwright/test").Page) {
  const found = await (await page.request.get("/api/v1/products", { params: { q: "CLS0191" } })).json() as { items: { id: string }[] };
  await page.goto(`/catalogue/products/${found.items[0]!.id}`);
  await expect(page.getByRole("heading", { name: PRODUCT, level: 1, exact: true })).toBeVisible();
}

test("the owner writes the shop texts once and every product page shows them", async ({ page }) => {
  test.skip(isPhone(page), "the full flow runs once, on the desktop");
  await signIn(page, OWNER);

  // R-1: Settings → Product page texts
  await page.goto("/settings/product-page");
  await page.getByLabel("Shipping").fill("Ships within 1–3 working days.\nDelivery takes 5–10 working days.");
  await page.getByLabel("Returns").fill("Returns are accepted only for damaged products.");
  await page.getByLabel("Disclaimer").fill(`Slight colour differences may occur. (${Date.now()})`);
  await expectAccessible(page);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Product page texts saved").first()).toBeVisible();

  await openProduct(page);
  await expect(page.getByRole("navigation", { name: "Where you are" })).toContainText("Products");
  await expect(page.getByRole("heading", { name: /^Variants \(\d+\)$/ })).toBeVisible();
  const specs = page.locator("section").filter({ has: page.getByRole("heading", { name: "Product Specifications" }) });
  await expect(specs).toContainText("HSN code");
  const policy = page.locator("section").filter({ has: page.getByRole("heading", { name: "Shipping & Returns Policy" }) });
  await expect(policy).toContainText("Delivery takes 5–10 working days.");
  await expect(page.locator("section").filter({ has: page.getByRole("heading", { name: "Care & Disclaimer" }) }))
    .toContainText("Slight colour differences");
  await expect(page.getByRole("heading", { name: "Product Description" })).toBeVisible();
  // R-3: one New variant button
  await expect(page.getByRole("button", { name: "New variant" })).toHaveCount(1);
  await expectAccessible(page);
  await page.screenshot({ path: test.info().outputPath("1-product.png"), fullPage: true });

  // R-2: Preview
  await page.getByRole("button", { name: "Preview" }).click();
  const preview = page.getByRole("dialog", { name: "Preview" });
  await expect(preview.getByRole("heading", { name: PRODUCT })).toBeVisible();
  await expect(preview).toContainText("Returns are accepted only for damaged products.");
  await page.waitForTimeout(400); // let the window finish fading in before the colour check
  await expectAccessible(page);
  await expect(preview).not.toContainText("Grams");
  await expect(preview.getByText("XL", { exact: true })).toBeVisible(); // sizes in capitals, as in the table
  await page.screenshot({ path: test.info().outputPath("2-preview.png") });
  await preview.getByRole("button", { name: "Close" }).first().click();

  // R-5: copy a SKU; R-4: the ••• menu archives a variant after asking
  const id = page.url().split("/").pop()!;
  const prod = await (await page.request.get(`/api/v1/products/${id}`)).json() as { variants: { sku: string; status: string }[] };
  const firstSku = prod.variants.filter((v) => v.status === "active").at(-1)!.sku;
  await page.getByRole("button", { name: `Copy SKU ${firstSku}` }).click();
  await expect(page.getByText(`${firstSku} copied`).first()).toBeVisible();
  await page.getByRole("button", { name: `More actions for ${firstSku}` }).click();
  await expect(page.getByRole("link", { name: "Open", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Archive variant" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Archive variant" }).click();
  await expect(page.getByText(`${firstSku} archived`).first()).toBeVisible();

  // R-6: Edit Product opens a full-width form; Cancel comes back
  await page.getByRole("button", { name: "Edit Product" }).click();
  await expect(page.getByRole("button", { name: "Save" })).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("heading", { name: PRODUCT, level: 1, exact: true })).toBeVisible();

  // The back arrow closes the form too
  await page.getByRole("button", { name: "Edit Product" }).click();
  await expect(page.getByRole("button", { name: "Save" })).toBeVisible();
  await page.getByRole("link", { name: "Back", exact: true }).click();
  await expect(page.getByRole("heading", { name: PRODUCT, level: 1, exact: true })).toBeVisible();

  // Staff see the page and the texts, without the owner's buttons
  await page.context().clearCookies();
  await signIn(page, STAFF);
  await openProduct(page);
  await expect(page.locator("section").filter({ has: page.getByRole("heading", { name: "Shipping & Returns Policy" }) }))
    .toContainText("Delivery takes 5–10 working days.");
  await expect(page.getByRole("button", { name: "Edit Product" })).toHaveCount(0);
});

test("the product page fits the screen and is accessible", async ({ page }) => {
  await signIn(page, OWNER);
  await openProduct(page);
  await page.waitForLoadState("networkidle");
  await expectAccessible(page);
  const sideways = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(sideways, "the product page scrolls sideways").toBe(false);
  await page.screenshot({ path: test.info().outputPath("product.png"), fullPage: true });
});
