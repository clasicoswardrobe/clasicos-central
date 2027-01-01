import { expect, test } from "@playwright/test";
import { expectAccessible, isPhone, OWNER, signIn, STAFF } from "./helpers";

/** Product descriptions with formatting (docs/rich-descriptions-design.md, H-1 to H-8). */
test("the owner formats a description with the toolbar and the HTML code view", async ({ page }) => {
  test.skip(isPhone(page), "the full flow runs once, on the desktop");
  await signIn(page, OWNER);
  await page.goto("/catalogue/products/new");
  await page.getByLabel("Category").selectOption({ label: "Kurtis" });
  await page.getByRole("textbox", { name: /^Name/ }).fill("Lace frock (formatted)");

  // Toolbar: bold text, then a table with a header row
  const box = page.getByRole("textbox", { name: "Description" });
  await box.click();
  await page.getByRole("button", { name: "Bold" }).click();
  await page.keyboard.type("Soft cotton");
  await page.getByRole("button", { name: "Bold" }).click();
  await page.keyboard.type(" with lace.");
  await page.getByRole("button", { name: "Insert table" }).click();
  await page.keyboard.type("Size");
  await expect(page.getByRole("button", { name: "Add a row below" })).toBeVisible();
  await expectAccessible(page);
  await page.screenshot({ path: test.info().outputPath("1-editor.png"), fullPage: true });

  // HTML code view: the code is there, and pasted code that is not allowed is removed when saving
  await page.getByRole("button", { name: "HTML code" }).click();
  const code = page.getByRole("textbox", { name: "Description" });
  await expect(code).toHaveValue(/<strong>Soft cotton<\/strong>/);
  await expect(code).toHaveValue(/<table/);
  const html = await code.inputValue();
  await code.fill(html + '<p>Care: <a href="https://clasicos.in/care">guide</a></p><script>alert(1)</script><img src="x">');
  await page.getByRole("button", { name: "HTML code" }).click();
  await page.getByRole("button", { name: "Save product" }).click();

  // The product page shows it formatted, with nothing unsafe left
  await expect(page.getByRole("heading", { name: "Lace frock (formatted)" })).toBeVisible();
  const shown = page.locator("section").filter({ has: page.getByRole("heading", { name: "Product Description" }) });
  await expect(shown.locator("strong")).toHaveText("Soft cotton");
  await expect(shown.getByRole("columnheader", { name: "Size" })).toBeVisible();
  await expect(shown.getByRole("link", { name: "guide" })).toHaveAttribute("href", "https://clasicos.in/care");
  await expect(shown.locator("script, img")).toHaveCount(0);
  await expectAccessible(page);
  await page.screenshot({ path: test.info().outputPath("2-product.png"), fullPage: true });
  const url = page.url();

  // Staff see it formatted too
  await page.context().clearCookies();
  await signIn(page, STAFF);
  await page.goto(url);
  await expect(page.locator("section strong", { hasText: "Soft cotton" })).toBeVisible();
});

test("the description editor fits the screen and is accessible", async ({ page }) => {
  await signIn(page, OWNER);
  await page.goto("/catalogue/products/new");
  await expect(page.getByRole("toolbar", { name: "Formatting" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expectAccessible(page);
  const sideways = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(sideways, "the product form scrolls sideways").toBe(false);
  await page.screenshot({ path: test.info().outputPath("editor.png"), fullPage: true });
});
