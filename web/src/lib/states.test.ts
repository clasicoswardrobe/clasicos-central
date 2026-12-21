import { describe, expect, it } from "vitest";
import { formatPhone, gstinState, parseIndianMobile } from "./states";

describe("states and phones", () => {
  it("reads the state from a GSTIN", () => {
    expect(gstinState("32AABCD1234E1Z5")).toEqual({ valid: true, state: "32" });
    expect(gstinState("32AABCD1234E1Z").valid).toBe(false);
    expect(gstinState("99AABCD1234E1Z5").valid).toBe(false);
  });
  it.each(["9876543210", "+91 98765 43210", "09876543210", "919876543210"])("accepts %s", (s) => expect(parseIndianMobile(s)).toBe("9876543210"));
  it.each(["12345", "5876543210", "98765432101"])("rejects %s", (s) => expect(parseIndianMobile(s)).toBeNull());
  it("formats +91 numbers", () => expect(formatPhone("+919876543210")).toBe("+91 98765 43210"));
});
