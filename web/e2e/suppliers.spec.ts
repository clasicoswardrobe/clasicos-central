import { expect, test, type Locator } from "@playwright/test";
import { OWNER, STAFF, expectAccessible, signIn } from "./helpers";

/** Picks a tab and waits for it to show as chosen (the URL changes first). */
async function pick(main: Locator, name: RegExp) {
  const tab = main.getByRole("radio", { name });
  await tab.click();
  await expect(tab).toHaveAttribute("aria-checked", "true");
}

test("the owner sees what each supplier is owed, edits a contact, starts a purchase and deactivates", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "table actions are checked on the desktop layout");
  await signIn(page, OWNER);
  await page.goto("/suppliers");
  const main = page.getByRole("main");
  await expect(main.getByText("Accounts payable")).toBeVisible();
  await expectAccessible(page);

  // "Owed money" leaves out settled suppliers (Demo Textiles' bill is paid; other tests may pay the rest).
  await pick(main, /^Owed money/);
  const rows = main.getByRole("row").locator("visible=true");
  await expect(rows.filter({ hasText: "Demo Textiles" })).toHaveCount(0);
  await expect(rows.filter({ hasText: "Settled" })).toHaveCount(0);
  await pick(main, /^All/);

  // Edit the contact person; it shows in the row.
  await main.getByRole("button", { name: "Edit Demo Textiles" }).locator("visible=true").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("textbox", { name: "Contact person" }).fill("Meera Nair (demo)");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toBeHidden();
  await expect(main.getByText("Meera Nair (demo)").locator("visible=true")).toBeVisible();

  // New purchase opens a bill with the supplier already chosen.
  await main.getByRole("link", { name: "New purchase from Demo Textiles" }).locator("visible=true").click();
  await expect(page).toHaveURL(/\/purchases\/new\?supplier=/);
  await expect(page.getByRole("combobox", { name: /^Supplier/ })).toHaveValue(/.+/);
  await expect(page.getByRole("combobox", { name: /^Supplier/ }).locator("option:checked")).toHaveText("Demo Textiles");

  // ••• → Make inactive, confirmed; it moves to the Inactive tab. Then make it active again.
  await page.goto("/suppliers");
  await main.getByRole("button", { name: "More for Demo Textiles" }).locator("visible=true").click();
  await page.getByRole("button", { name: "Make inactive" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Make inactive" }).click();
  await expect(page.getByText("1 supplier updated").first()).toBeVisible();
  await pick(main, /^Inactive/);
  await expect(main.getByRole("row").locator("visible=true").filter({ hasText: "Demo Textiles" })).toHaveCount(1);
  await main.getByRole("button", { name: "More for Demo Textiles" }).locator("visible=true").click();
  await page.getByRole("button", { name: "Make active" }).click();
  await expect(page.getByText("1 supplier updated").first()).toBeVisible();
});

test("staff see suppliers and who is owed, without amounts", async ({ page }) => {
  await signIn(page, STAFF);
  await page.goto("/suppliers");
  const main = page.getByRole("main");
  await expect(main.getByText("Suppliers owed")).toBeVisible();
  await expect(main.getByText("Accounts payable")).toHaveCount(0);
  await expect(main.getByText("₹")).toHaveCount(0);
  await expect(main.getByRole("button", { name: "New supplier" })).toHaveCount(0);
  await expectAccessible(page);
});
