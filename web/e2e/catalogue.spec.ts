import { expect, test } from "@playwright/test";
import { expectAccessible, isPhone, OWNER, signIn } from "./helpers";

const CSV = [
  "Handle,Title,Body (HTML),Vendor,Type,Tags,Published,Option1 Name,Option1 Value,Option2 Name,Option2 Value,Option3 Name,Option3 Value,Variant SKU,Variant Grams,Variant Inventory Qty,Variant Price,Variant Compare At Price,Image Src",
  "e2e-anarkali,E2E Anarkali,,Clasicos,Kurti,,TRUE,Size,M,Color,Blue,,,E2E-ANK-M,250,2,1299.00,,",
  "e2e-anarkali,,,,,,,,L,,Blue,,,E2E-ANK-L,250,1,1299.00,,",
  "e2e-anarkali,,,,,,,,XL,,Blue,,,E2E-ANK-L,250,1,1299.00,,",
].join("\n") + "\n";

test("the owner fixes tax in bulk, archives, restores and duplicates products", async ({ page }) => {
  test.skip(isPhone(page), "bulk selection and row actions are in the desktop table");
  await signIn(page, OWNER);
  await page.goto("/catalogue");
  await expect(page.getByRole("row", { name: /Ethereal Ivory Long Frock/ })).toContainText("4 variants");
  await expect(page.getByRole("row", { name: /Ethereal Ivory Long Frock/ })).toContainText("6204 · 5%");
  await expectAccessible(page);

  // Bulk: set HSN and GST on two products, then export them
  await page.getByRole("checkbox", { name: "Select Silk festive kurti (demo)" }).check();
  await page.getByRole("checkbox", { name: "Select Wireless earbuds (demo)" }).check();
  await expect(page.getByText("2 products selected")).toBeVisible();
  const href = await page.getByRole("link", { name: "Export selected" }).getAttribute("href");
  const rows = (await (await page.request.get(href!)).text()).trim().split("\n");
  expect(rows).toHaveLength(3);
  expect(rows[0]).toMatch(/^Product,Style code,Category/);
  await page.getByRole("button", { name: "Set HSN & GST" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("HSN code").fill("6204");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("2 products updated").first()).toBeVisible();
  await expect(page.getByRole("row", { name: /Wireless earbuds/ })).toContainText("6204 · 18%");

  // Archive from the ••• menu, then restore from the Archived tab
  await page.getByRole("button", { name: "More actions for Silk festive kurti (demo)" }).locator("visible=true").click();
  await page.getByRole("button", { name: "Archive" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Archive" }).click();
  await expect(page.getByText("1 product updated").first()).toBeVisible();
  await page.getByRole("radio", { name: /^Archived/ }).or(page.getByRole("button", { name: /^Archived/ })).first().click();
  await page.getByRole("checkbox", { name: "Select Silk festive kurti (demo)" }).check();
  await page.getByRole("button", { name: "Restore" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Restore" }).click();
  await expect(page.getByText("No products found")).toBeVisible();

  // Duplicate opens a new-product form with the details copied
  await page.goto("/catalogue");
  await page.getByRole("link", { name: "Duplicate Ethereal Ivory Long Frock - CLS0191" }).locator("visible=true").click();
  await expect(page.getByLabel("Name")).toHaveValue("Ethereal Ivory Long Frock - CLS0191 (copy)");
  await expect(page.getByText(/Variants aren't copied/)).toBeVisible();
});

test("the owner imports products from a Shopify CSV after checking the report", async ({ page }) => {
  test.skip(isPhone(page), "the desktop run imports; one import is enough");
  await signIn(page, OWNER);
  await page.goto("/catalogue/import");
  await page.locator('input[type="file"]').first().setInputFiles({ name: "products.csv", mimeType: "text/csv", buffer: Buffer.from(CSV) });
  await page.getByLabel("Category for unknown types").selectOption({ label: "Kurtis" });
  await expectAccessible(page);
  await page.getByRole("button", { name: "Check the file" }).click();
  // The repeated SKU is a problem row; the rest is ready
  await expect(page.getByText("2 rows ready")).toBeVisible();
  await expect(page.getByText("1 row with a problem")).toBeVisible();
  await page.getByRole("button", { name: "Import, skipping rows with problems" }).click();
  await expect(page.getByText("Import finished")).toBeVisible();
  await expect(page.getByText("1 product and 2 variants added.")).toBeVisible();
  await page.getByRole("link", { name: "See products" }).click();
  await expect(page.getByRole("row", { name: /E2E Anarkali/ })).toContainText("2 variants");
});
