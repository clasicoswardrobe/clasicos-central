import { describe, expect, it } from "vitest";
import { formatPaise, paiseToInput, parseRupeesToPaise } from "./money";

describe("formatPaise", () => {
  it.each([
    [0, "₹0.00"],
    [5, "₹0.05"],
    [99900, "₹999.00"],
    [12345600, "₹1,23,456.00"],
    [1000000001, "₹1,00,00,000.01"],
    [-250, "−₹2.50"],
  ])("%i -> %s", (p, s) => expect(formatPaise(p)).toBe(s));
  it("shows a dash for missing values", () => {
    expect(formatPaise(null)).toBe("—");
    expect(formatPaise(undefined)).toBe("—");
    expect(formatPaise(Number.NaN)).toBe("—");
  });
  it("can show a plus sign", () => expect(formatPaise(100, { sign: true })).toBe("+₹1.00"));
});

describe("parseRupeesToPaise", () => {
  it.each([
    ["1050", 105000],
    ["1,050.5", 105050],
    ["1,05,050.55", 10505055],
    ["₹ 999", 99900],
    ["0.1", 10],
    ["0.29", 29], // 0.29 * 100 is 28.999… in floating point; this must still be 29
    ["1.", 100],
    ["  12  ", 1200],
  ])("%s -> %i", (s, p) => expect(parseRupeesToPaise(s)).toBe(p));
  it.each(["", "abc", "1.234", "-5", "1e3", "12.3.4", "₹"])("rejects %j", (s) => expect(parseRupeesToPaise(s)).toBeNull());
  it("round-trips with paiseToInput", () => {
    for (const p of [0, 1, 10, 99, 100, 105050, 123456789]) expect(parseRupeesToPaise(paiseToInput(p))).toBe(p);
  });
});
