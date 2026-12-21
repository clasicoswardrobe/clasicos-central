import { expect, test } from "@playwright/test";
import { expectAccessible, signIn, STAFF } from "./helpers";

test("wrong password is refused, right one signs in, sign out returns to sign in", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/sign-in/);
  await expectAccessible(page);
  await page.getByRole("textbox", { name: "Username" }).fill("asha");
  await page.getByRole("textbox", { name: "Password", exact: true }).fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("don't match");
  await signIn(page, STAFF);
  await expectAccessible(page);
  await page.goto("/profile");
  await page.locator("#main").getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/sign-in/);
  await page.goto("/invoices");
  await expect(page).toHaveURL(/\/sign-in/);
});
