import { describe, expect, it } from "vitest";
import { formatQty, parseQty, qtyStep, stepQty } from "./qty";

describe("qty", () => {
  it("steps by 1 for pieces and 0.001 for metres", () => {
    expect(qtyStep("piece")).toBe("1");
    expect(qtyStep("metre")).toBe("0.001");
  });
  it("formats without trailing zeros", () => {
    expect(formatQty("2.500")).toBe("2.5");
    expect(formatQty("3.000")).toBe("3");
    expect(formatQty("10")).toBe("10");
    expect(formatQty(null)).toBe("—");
  });
  it("parses pieces as whole numbers", () => {
    expect(parseQty("3", "piece")).toBe("3");
    expect(parseQty("2.5", "piece")).toBeNull();
    expect(parseQty("0", "piece")).toBeNull();
    expect(parseQty("0", "piece", { allowZero: true })).toBe("0");
  });
  it("parses metres to 3 places", () => {
    expect(parseQty("2.125", "metre")).toBe("2.125");
    expect(parseQty("2.1255", "metre")).toBeNull();
  });
  it("steps without going below zero or drifting", () => {
    expect(stepQty("1", "piece", -1)).toBe("0");
    expect(stepQty("0", "piece", -1)).toBe("0");
    expect(stepQty("2.1", "metre", 1)).toBe("3.1");
    expect(stepQty("0.3", "metre", -1)).toBe("0");
  });
});
