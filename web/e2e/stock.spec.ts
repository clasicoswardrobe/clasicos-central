import { expect, test } from "@playwright/test";
import { expectAccessible, isPhone, OWNER, signIn, STAFF } from "./helpers";

test("a count with a gap needs a reason before it submits", async ({ page }) => {
  test.skip(isPhone(page), "the demo has one open count; the desktop run submits it");
  await signIn(page, STAFF);
  await page.goto("/counts");
  await page.getByRole("row", { name: /STORE-1/ }).getByRole("link").first().click();
  await expect(page.getByRole("table", { name: "Items to count" })).toBeVisible();
  await expectAccessible(page);
  const field = page.getByLabel("Counted for CLS0192-B-M");
  await field.fill("1");
  await expect(page.getByText("All saved")).toBeVisible();
  await page.getByRole("button", { name: "Review and submit" }).click();
  const dialog = page.getByRole("dialog", { name: "Submit count?" });
  await dialog.getByRole("button", { name: "Submit count" }).click();
  // Staff learn which items differ, never by how much.
  const reason = dialog.getByLabel("Reason for CLS0186-PINK-M");
  await expect(reason).toBeVisible();
  await expect(dialog.getByText(/[+−-]\d/)).toHaveCount(0);
  for (const sel of await dialog.getByRole("combobox").all()) await sel.selectOption("miscount");
  await dialog.getByRole("button", { name: "Submit count" }).click();
  await expect(page.getByText("Submitted").first()).toBeVisible();
});

test("phone count shows one item at a time", async ({ page }) => {
  test.skip(!isPhone(page), "phone layout");
  await signIn(page, STAFF);
  await page.goto("/counts");
  await page.getByRole("link", { name: /STORE-1/ }).first().click();
  await expect(page.getByText(/Item 1 of \d+/)).toBeVisible();
  await expect(page.getByRole("progressbar", { name: "Count progress" })).toBeVisible();
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByText(/Item 2 of \d+/)).toBeVisible();
  await expectAccessible(page);
});

test("the owner sees the loss and approves a write-off", async ({ page }) => {
  test.skip(isPhone(page), "the demo has one pending write-off; the desktop run approves it");
  await signIn(page, OWNER);
  await page.goto("/write-offs");
  await page.getByRole("row", { name: /CLS0192-B-M/ }).getByRole("link").first().click();
  await expect(page.getByText("Loss if approved")).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /Approve · ₹/ }).click();
  await expect(page.getByText("Approved").first()).toBeVisible();
});

test("the owner adjusts stock, sees low items and reorders them", async ({ page }) => {
  test.skip(isPhone(page), "actions sit in the desktop table");
  await signIn(page, OWNER);
  await page.goto("/stock");
  await expect(page.getByRole("radio", { name: /^Low/ }).or(page.getByRole("button", { name: /^Low/ })).first()).toBeVisible();
  await expectAccessible(page);

  // Adjust: record a recount of the silk kurti, 3 on record, 2 counted
  await page.getByRole("button", { name: "Adjust stock of DEMO-SILK-M" }).locator("visible=true").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Counted quantity").fill("2");
  await expect(dialog.getByText("Change: -1")).toBeVisible();
  await dialog.getByLabel("Reason").fill("Recount after a delivery");
  await dialog.getByRole("button", { name: "Save adjustment" }).click();
  await expect(page.getByText(/DEMO-SILK-M/).locator("visible=true").first()).toBeVisible();
  await expect(page.getByRole("row", { name: /DEMO-SILK-M/ })).toContainText("2");

  // Low tab: the ivory frock is below its minimum (earlier tests sell some); Reorder pre-fills a purchase from its last bill
  await page.getByText("See low items").click();
  await expect(page.getByRole("row", { name: /CLS0191-WHITE-M/ })).toContainText(/Low \(\d+ of 5\)/);
  await page.getByRole("link", { name: "Reorder CLS0191-WHITE-M" }).locator("visible=true").click();
  await expect(page.getByText(/Items to reorder are filled in/)).toBeVisible();
  await expect(page.getByRole("combobox", { name: /^Supplier/ })).not.toHaveValue("");
  await expect(page.getByText("CLS0191-WHITE-M")).toBeVisible();
  // Suggested: back up to twice the minimum
  await expect(page.getByLabel("Qty")).toHaveValue(/^([6-9]|10)$/);
});
