import { expect, test } from "@playwright/test";
import { OWNER, expectAccessible, signIn } from "./helpers";

test("home: chart ranges, global search and an alert's reorder link", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "keyboard shortcut and chart tabs are checked once");
  await signIn(page, OWNER);
  const main = page.getByRole("main");

  // The sales chart switches between today, 7 and 30 days.
  await expect(main.getByRole("heading", { name: "Sales today, by hour" })).toBeVisible();
  await expect(main.getByText(/Store \d+%/)).toBeVisible();
  await main.getByRole("radio", { name: "30 days" }).check();
  await expect(main.getByRole("heading", { name: "Sales, last 30 days" })).toBeVisible();
  await main.getByRole("radio", { name: "Last 7 days" }).check();
  await expect(main.getByRole("heading", { name: "Sales, last 7 days" })).toBeVisible();
  await expectAccessible(page);

  // Ctrl/⌘K opens search; typing finds the demo customer, Enter opens them.
  await page.keyboard.press("ControlOrMeta+k");
  const box = page.getByRole("combobox", { name: "Search" });
  await expect(box).toBeFocused();
  await box.fill("priya");
  const hit = page.getByRole("option", { name: /Priya Rao/ });
  await expect(hit.first()).toBeVisible();
  await expectAccessible(page);
  await box.press("ArrowDown");
  await box.press("Enter");
  await expect(page).toHaveURL(/\/customers\//);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Priya Rao");

  // A low-stock alert on Home offers Reorder, which opens a purchase for that item.
  await page.goto("/");
  await main.getByRole("radio", { name: /^Stock/ }).check();
  const reorder = main.getByRole("link", { name: "Reorder" }).first();
  await expect(reorder).toBeVisible();
  await reorder.click();
  await expect(page).toHaveURL(/\/purchases\/new/);
});
