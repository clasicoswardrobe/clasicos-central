import { expect, test } from "@playwright/test";
import { expectAccessible, invoiceCount, isPhone, OWNER, signIn, STAFF } from "./helpers";

test("staff make an invoice by SKU and get the number", async ({ page }) => {
  await signIn(page, STAFF);
  await page.goto("/invoices/new");
  await expectAccessible(page);
  const scan = page.getByLabel("Scan or type a SKU");
  await scan.fill("cls0192-b-m");
  await scan.press("Enter");
  await expect(page.getByText("CLS0192-B-M").first()).toBeVisible();
  const save = page.getByRole("button", { name: /Save invoice · ₹/ });
  await expect(save).toBeEnabled();
  await expectAccessible(page);
  await save.click();
  await expect(page.getByRole("heading", { name: "Invoice saved" })).toBeVisible();
  await expect(page.getByText(/INV-/).first()).toBeVisible();
});

test("a dropped connection during save, then the retry, makes exactly one invoice", async ({ page }) => {
  await signIn(page, STAFF);
  const before = await invoiceCount(page);
  let dropped = false;
  // The first save reaches the server, but the reply is lost on the way back.
  await page.route("**/api/v1/invoices", async (route) => {
    if (route.request().method() === "POST" && !dropped) {
      dropped = true;
      await route.fetch();
      return route.abort("connectionreset");
    }
    return route.continue();
  });
  await page.goto("/invoices/new");
  const scan = page.getByLabel("Scan or type a SKU");
  await scan.fill("CLS0191-WHITE-M");
  await scan.press("Enter");
  await page.getByRole("button", { name: /Save invoice · ₹/ }).click();
  await expect(page.getByRole("heading", { name: "Invoice saved" })).toBeVisible({ timeout: 15_000 });
  expect(dropped).toBe(true);
  expect(await invoiceCount(page)).toBe(before + 1);
});

test("going offline shows the banner and keeps the form", async ({ page, context }) => {
  await signIn(page, STAFF);
  await page.goto("/invoices/new");
  const scan = page.getByLabel("Scan or type a SKU");
  await scan.fill("CLS0192-B-M");
  await scan.press("Enter");
  await expect(page.getByText("CLS0192-B-M").first()).toBeVisible();
  await context.setOffline(true);
  await expect(page.getByText("You're offline")).toBeVisible();
  await expect(page.getByText("CLS0192-B-M").first()).toBeVisible();
  await context.setOffline(false);
  await expect(page.getByText("You're offline")).toBeHidden();
});

test("the owner cancels an invoice with a reason", async ({ page }) => {
  await signIn(page, OWNER);
  await page.goto("/invoices/new");
  const scan = page.getByLabel("Scan or type a SKU");
  await scan.fill("CLS0192-B-M");
  await scan.press("Enter");
  await page.getByRole("button", { name: /Save invoice · ₹/ }).click();
  await expect(page.getByRole("heading", { name: "Invoice saved" })).toBeVisible();
  await page.getByRole("link", { name: "View invoice" }).click();
  await page.getByRole("button", { name: "Cancel invoice" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Reason").fill("Customer changed their mind at the counter");
  await dialog.getByRole("button", { name: "Cancel invoice" }).click();
  await expect(page.getByText("Cancelled", { exact: true }).first()).toBeVisible();
});

test("the owner filters invoices by tab, prints and exports a selection, and cancels from the row menu", async ({ page }) => {
  test.skip(isPhone(page), "bulk selection and row menus are in the desktop table");
  await signIn(page, OWNER);
  await page.goto("/invoices");
  await expect(page.getByText("Total invoiced")).toBeVisible();
  await expectAccessible(page);

  // COD tab: just the godown COD order
  await page.getByRole("radio", { name: /^COD pending/ }).click();
  await expect(page.getByRole("row", { name: /GODOWN/ })).toContainText("COD pending");
  await expect(page.getByRole("row", { name: /STORE-1/ })).toHaveCount(0);
  await page.getByRole("radio", { name: /^All/ }).click();

  // Select two invoices: one PDF with both, and a CSV with both
  const boxes = page.getByRole("checkbox", { name: /^Select INV-/ });
  await boxes.nth(0).check();
  await boxes.nth(1).check();
  await expect(page.getByText("2 invoices selected")).toBeVisible();
  const pdf = await page.request.get((await page.getByRole("link", { name: "Print", exact: true }).getAttribute("href"))!);
  expect(pdf.headers()["content-type"]).toContain("application/pdf");
  const csv = await page.request.get((await page.getByRole("link", { name: "Export selected" }).getAttribute("href"))!);
  expect((await csv.text()).trim().split("\n")).toHaveLength(3);

  // ••• → Cancel opens the cancel dialog on the invoice
  await page.getByRole("checkbox", { name: /^Select INV-/ }).nth(0).uncheck();
  const row = page.getByRole("row", { name: /Paid/ }).first();
  const number = (await row.locator("[class*=invNo]").textContent())!;
  await row.getByRole("button", { name: `More actions for ${number}` }).click();
  await page.getByRole("link", { name: "Cancel invoice" }).click();
  await expect(page.getByRole("dialog", { name: new RegExp(number) })).toBeVisible();
});
