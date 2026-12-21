import { expect, test } from "@playwright/test";
import { expectAccessible, OWNER, signIn } from "./helpers";

// A tiny valid PDF.
const PDF = Buffer.from("%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n");

test("the owner records an expense and uploads the bill", async ({ page }) => {
  await signIn(page, OWNER);
  await page.goto("/expenses/new");
  await page.getByLabel("Category").selectOption({ label: "Instagram ads" });
  await page.getByLabel("Amount").fill("1500");
  await page.getByLabel("GST").fill("270");
  await page.getByLabel("Paid to").fill("Meta (e2e)");
  await expectAccessible(page);
  await page.getByRole("button", { name: "Save expense" }).click();
  await expect(page.getByRole("heading", { name: "Edit expense" })).toBeVisible();
  await page.getByLabel("Bill photo or PDF").setInputFiles({ name: "bill.pdf", mimeType: "application/pdf", buffer: PDF });
  await expect(page.getByText("Uploaded bill.pdf")).toBeVisible();
  await expect(page.getByRole("link", { name: "Download the bill" })).toBeVisible();
});
