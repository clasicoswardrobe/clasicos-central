import { describe, expect, it } from "vitest";
import { currentPeriod, financialYear, formatDate, presetRange, todayIst } from "./dates";

describe("dates", () => {
  it("does not shift a date-only value across time zones", () => expect(formatDate("2026-04-01")).toBe("01 Apr 2026"));
  it("uses IST for today", () => {
    // 20:00 UTC on 31 March is 01:30 on 1 April in IST
    expect(todayIst(new Date("2026-03-31T20:00:00Z"))).toBe("2026-04-01");
  });
  it("labels the financial year April to March", () => {
    expect(financialYear("2026-03-31")).toBe("2025-26");
    expect(financialYear("2026-04-01")).toBe("2026-27");
    expect(financialYear("2099-12-01")).toBe("2099-00");
  });
  it("builds preset ranges", () => {
    expect(presetRange("today", "2026-12-21")).toEqual({ from: "2026-12-21", to: "2026-12-21" });
    expect(presetRange("this_week", "2026-12-21")).toEqual({ from: "2026-12-21", to: "2026-12-21" }); // a Monday
    expect(presetRange("this_week", "2026-12-27")).toEqual({ from: "2026-12-21", to: "2026-12-27" });
    expect(presetRange("this_month", "2026-12-21")).toEqual({ from: "2026-12-01", to: "2026-12-21" });
    expect(presetRange("this_fy", "2027-02-10")).toEqual({ from: "2026-04-01", to: "2027-02-10" });
    expect(currentPeriod("2026-12-21")).toBe("2026-12");
  });
});
