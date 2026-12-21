import { describe, expect, it } from "vitest";
import { SubmissionKey, stableJson } from "./idempotency";

describe("SubmissionKey", () => {
  it("reuses the key when the same body is retried", () => {
    const k = new SubmissionKey();
    const a = k.for({ lines: [{ qty: "1" }], b: 1 });
    expect(k.for({ b: 1, lines: [{ qty: "1" }] })).toBe(a);
  });
  it("makes a new key when the body changes after a failed save", () => {
    const k = new SubmissionKey();
    const a = k.for({ qty: "1" });
    const b = k.for({ qty: "2" });
    expect(b).not.toBe(a);
    expect(k.for({ qty: "2" })).toBe(b);
  });
  it("starts over after reset", () => {
    const k = new SubmissionKey();
    const a = k.for({ x: 1 });
    k.reset();
    expect(k.for({ x: 1 })).not.toBe(a);
  });
  it("sorts keys for comparison", () => expect(stableJson({ b: 1, a: { d: 1, c: 2 } })).toBe('{"a":{"c":2,"d":1},"b":1}'));
});
