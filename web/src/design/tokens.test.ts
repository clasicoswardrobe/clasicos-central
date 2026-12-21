import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

/** WCAG 2.2 AA contrast for the colour pairs the components use (Phase 2, 7.1). */
const css = readFileSync(resolve(__dirname, "tokens.css"), "utf8");
const root = css.slice(0, css.indexOf("}"));
const token = (name: string): string => {
  const m = new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`).exec(root);
  if (!m?.[1]) throw new Error(`token ${name} not found`);
  return m[1];
};
const lum = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a: string, b: string) => {
  const [x, y] = [lum(token(a)), lum(token(b))].sort((p, q) => q - p) as [number, number];
  return (x + 0.05) / (y + 0.05);
};

describe("colour tokens", () => {
  it.each([
    ["colour-text-primary", "colour-surface"],
    ["colour-text-primary", "colour-surface-raised"],
    ["colour-text-secondary", "colour-surface"],
    ["colour-text-secondary", "colour-surface-raised"],
    ["colour-brand-contrast", "colour-brand"],
    ["colour-brand", "colour-surface-raised"],
    ["colour-danger-contrast", "colour-danger"],
    ["colour-success", "colour-success-soft"],
    ["colour-warning", "colour-warning-soft"],
    ["colour-danger", "colour-danger-soft"],
    ["colour-info", "colour-info-soft"],
    ["colour-warning", "colour-surface-raised"],
    ["colour-nav-text", "colour-nav-bg"],
    ["colour-nav-muted", "colour-nav-bg"],
    ["colour-nav-active-text", "colour-nav-active"],
    ["colour-text-secondary", "colour-surface-sunken"],
    ["colour-brand", "colour-brand-soft"],
  ])("%s on %s meets 4.5:1", (fg, bg) => expect(ratio(fg, bg)).toBeGreaterThanOrEqual(4.5));
  it.each([
    ["colour-border-strong", "colour-surface-raised"],
    ["colour-focus", "colour-surface-raised"],
    ["colour-chart-line", "colour-surface-raised"],
    ["colour-nav-active", "colour-nav-bg"],
  ])("%s on %s meets 3:1 for controls", (fg, bg) => expect(ratio(fg, bg)).toBeGreaterThanOrEqual(3));
});
