import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

export const OWNER = { username: "owner", password: "demo-owner-2026" };
export const STAFF = { username: "asha", password: "demo-staff-2026" };

export async function signIn(page: Page, who: { username: string; password: string }) {
  await page.goto("/sign-in");
  await page.getByRole("textbox", { name: "Username" }).fill(who.username);
  await page.getByRole("textbox", { name: "Password", exact: true }).fill(who.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Hello");
}

export const isPhone = (page: Page) => (page.viewportSize()?.width ?? 1280) < 600;

/** Goes to a screen through the navigation: the bottom bar or More on a phone, the rail on a desktop. */
export async function navTo(page: Page, name: string) {
  const nav = page.getByRole("navigation");
  const direct = nav.getByRole("link", { name, exact: true });
  if (await direct.first().isVisible()) return direct.first().click();
  await nav.getByRole("link", { name: "More", exact: true }).first().click();
  await page.getByRole("main").getByRole("link", { name, exact: true }).click();
}

/** WCAG 2.2 AA: no violations. */
export async function expectAccessible(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

/** Counts this user's invoices through the API (same cookie as the page). */
export async function invoiceCount(page: Page): Promise<number> {
  const r = await page.request.get("/api/v1/invoices?limit=1");
  const j = (await r.json()) as { total_estimate: number };
  return j.total_estimate;
}
