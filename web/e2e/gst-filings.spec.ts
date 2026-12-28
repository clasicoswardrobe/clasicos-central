import { expect, test, type Page } from "@playwright/test";
import { expectAccessible as axe, OWNER, signIn, STAFF } from "./helpers";

/** GST filings (docs/gst-filings-design.md). The files are made up. */
const PDF = (text: string) => Buffer.from(`%PDF-1.4 ${text}\n`);

/** Last month, which is the month filed this month: "2026-11" and "November 2026". */
function lastMonth(): { period: string; label: string } {
  const now = new Date();
  const d = new Date(Date.UTC(now.getFullYear(), now.getMonth() - 1, 1));
  return {
    period: `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`,
    label: new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }).format(d),
  };
}

async function navTo(page: Page, name: string) {
  const nav = page.getByRole("navigation");
  const link = nav.getByRole("link", { name, exact: true });
  if (await link.first().isVisible()) return link.first().click();
  await nav.getByRole("link", { name: "More", exact: true }).first().click();
  await page.getByRole("main").getByRole("link", { name: new RegExp(`^${name}`) }).click();
}

async function expectAccessible(page: Page) {
  await page.locator("nav [class*=railScroll]").evaluate((e) => e.scrollTo(0, 0)).catch(() => undefined);
  await axe(page);
}

async function noSideways(page: Page, what: string) {
  const sideways = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(sideways, `${what} scrolls sideways`).toBe(false);
}

async function shot(page: Page, name: string) {
  await page.screenshot({ path: test.info().outputPath(`${name}.png`), fullPage: true });
}

test("the owner records a month's GST filing, its late fee and its documents", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the full flow runs once");
  const { period, label } = lastMonth();
  const filed = `${period}-20` > new Date().toISOString().slice(0, 10) ? new Date().toISOString().slice(0, 10) : `${period}-20`;
  await signIn(page, OWNER);
  await navTo(page, "GST filings");
  await expect(page.getByRole("heading", { name: "GST filings", level: 1 })).toBeVisible();
  await expect(page.getByText(/GST paid with a return is not an expense/)).toBeVisible();
  await page.getByRole("link", { name: label }).click();

  // Record the month
  await expect(page.getByRole("heading", { name: `GST filing · ${label}` })).toBeVisible();
  await expect(page.getByText("Not recorded")).toBeVisible();
  await page.getByRole("group", { name: "GSTR-1" }).getByLabel("Filed on").fill(filed);
  await page.getByRole("group", { name: "GSTR-1" }).getByLabel("ARN").fill("AA3212260123456");
  await page.getByRole("group", { name: "GSTR-3B" }).getByLabel("Filed on").fill(filed);
  const pay = page.getByRole("group", { name: "Payment" });
  await pay.getByLabel("Tax paid").fill("1500");
  await pay.getByLabel("Paid on").fill(filed);
  await pay.getByLabel("Challan number").fill("26123200012345");
  await pay.getByLabel("Late fee and interest").fill("50");
  await expectAccessible(page);
  await shot(page, "1-record");
  await page.getByRole("button", { name: "Save filing" }).click();
  await expect(page.getByText(`GST filing for ${label} saved`).first()).toBeVisible();
  await expect(page.getByText("Filed", { exact: true })).toBeVisible();
  await expect(page.getByText("₹1,500.00")).toBeVisible();

  // The late fee became an expense
  await page.getByRole("link", { name: "Open expense" }).click();
  await expect(page.getByText(/Late fee and interest, GST returns for/)).toBeVisible();
  await page.goBack();

  // Documents: add, then replace with a reason; the old one stays as an earlier version
  await page.getByLabel("What is it?").selectOption({ label: "GSTR-3B" });
  await page.getByLabel("Choose file").setInputFiles({ name: "gstr3b-wrong.pdf", mimeType: "application/pdf", buffer: PDF("wrong") });
  await expect(page.getByText(/gstr3b-wrong\.pdf/).first()).toBeVisible();
  await page.getByRole("button", { name: "Replace" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Why is it being replaced?").fill("Uploaded October's return by mistake");
  await dialog.getByLabel("New file").setInputFiles({ name: "gstr3b.pdf", mimeType: "application/pdf", buffer: PDF("right") });
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText("Earlier versions")).toBeVisible();
  await expect(page.getByText(/Uploaded October's return by mistake/)).toBeVisible();
  await expectAccessible(page);
  await shot(page, "2-filing");

  // Changing the entry needs a reason
  await page.getByRole("button", { name: "Change" }).click();
  await page.getByRole("group", { name: "Payment" }).getByLabel("Late fee and interest").fill("100");
  const save = page.getByRole("button", { name: "Save changes" });
  await expect(save).toBeDisabled();
  await page.getByLabel("Why are you changing it?").fill("Interest added by the portal");
  await save.click();
  await expect(page.getByText(`GST filing for ${label} changed`).first()).toBeVisible();
  await expect(page.getByText("₹100.00")).toBeVisible();

  // The year shows the month as filed, with its documents
  await page.getByRole("link", { name: "Back" }).first().click();
  const row = page.getByRole("row", { name: new RegExp(label) });
  await expect(row.getByText("Filed")).toBeVisible();
  await expect(row.getByText("₹1,500.00")).toBeVisible();
});

test("the GST filing screens fit the screen and are accessible", async ({ page }) => {
  const { period } = lastMonth();
  await signIn(page, OWNER);
  await navTo(page, "GST filings");
  await expect(page.getByRole("heading", { name: "GST filings", level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expectAccessible(page);
  await noSideways(page, "GST filings");
  await shot(page, "screen-gst-filings");
  await page.goto(`/gst-filings/${period}`);
  await expect(page.getByRole("heading", { name: /GST filing · / })).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expectAccessible(page);
  await noSideways(page, "GST filing month");
  await shot(page, "screen-gst-filing-month");
});

test("staff cannot see or open GST filings", async ({ page }) => {
  await signIn(page, STAFF);
  await expect(page.getByRole("navigation").getByRole("link", { name: "GST filings" })).toHaveCount(0);
  await page.goto("/gst-filings");
  await expect(page.getByRole("heading", { name: "You don't have access to this" })).toBeVisible();
});
