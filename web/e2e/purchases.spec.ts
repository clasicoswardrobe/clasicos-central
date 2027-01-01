import { expect, test } from "@playwright/test";
import { expectAccessible, OWNER, signIn } from "./helpers";

test("the owner pays an unpaid bill, exports bills and continues a draft", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "bulk selection is a desktop table feature");
  await signIn(page, OWNER);
  await page.goto("/purchases?tab=unpaid");
  await page.getByRole("checkbox", { name: "Select bill DG-77" }).check();
  await expect(page.getByText("1 bill selected")).toBeVisible();
  await expectAccessible(page);

  // Export the selection: a CSV with the header and one bill
  const href = await page.getByRole("link", { name: "Export selected" }).getAttribute("href");
  const csv = await page.request.get(href!);
  expect(csv.headers()["content-type"]).toContain("text/csv");
  const rows = (await csv.text()).trim().split("\n");
  expect(rows).toHaveLength(2);
  expect(rows[1]).toContain("DG-77");

  // Mark it paid by bank transfer
  await page.getByRole("button", { name: "Mark as paid" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Payment mode").selectOption({ label: "Bank transfer" });
  await dialog.getByRole("button", { name: "Mark as paid" }).click();
  await expect(page.getByText("1 bill marked paid").first()).toBeVisible();
  await page.getByRole("radio", { name: /^All/ }).or(page.getByRole("button", { name: /^All$/ })).first().click();
  // The demo bill can fall in last month, so look at the whole year
  await page.getByLabel("Dates").selectOption({ label: "This financial year" });
  await expect(page.getByText("Paid · Bank transfer").first()).toBeVisible();

  // The demo draft opens in the form with its details
  await page.goto("/purchases?tab=drafts");
  await page.getByRole("link", { name: "Continue the draft DT-1002" }).click();
  await expect(page.getByLabel("Bill number")).toHaveValue("DT-1002");
  await expect(page.getByText(/Continuing a draft saved/)).toBeVisible();
});
