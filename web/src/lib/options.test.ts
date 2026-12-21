import { describe, expect, it } from "vitest";
import { formatOptions } from "./options";

describe("formatOptions", () => {
  it("hides import bookkeeping and objects", () => {
    expect(formatOptions({ size: "l", colour: "white", _shopify: "{'grams': '0.0'}", meta: { a: 1 } })).toBe("L · White");
  });
  it("keeps the order and skips empty values", () => {
    expect(formatOptions({ size: "xl", colour: "", sleeve_length: "3/4", pieces: 2 })).toBe("XL · 3/4 · 2");
  });
  it("handles nothing", () => expect(formatOptions(undefined)).toBe(""));
});
