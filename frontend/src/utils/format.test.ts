import { describe, expect, it } from "vitest";
import { formatDate, formatDelta, formatDuration, formatMonth, formatPercent } from "./format";
import { explainError, STATUS_LABELS } from "./labels";

describe("format helpers", () => {
  it("formats ISO dates in Israeli day-first order", () => {
    expect(formatDate("2026-11-05")).toBe("05/11/2026");
    expect(formatDate(null)).toBe("—");
  });

  it("formats percentages and deltas in percentage points", () => {
    expect(formatPercent(0.9908)).toBe("99.1%");
    expect(formatDelta(-0.0213)).toBe("−2.1 נק'");
    expect(formatDelta(0.01)).toBe("+1.0 נק'");
  });

  it("keeps technical units left-to-right", () => {
    expect(formatDuration(149).endsWith("149 ms")).toBe(true);
    expect(formatDuration(149).charCodeAt(0)).toBe(0x200e);
    expect(formatMonth("2026-12")).toBe("דצמ 26");
  });

  it("has Hebrew labels for every status and explains known error codes", () => {
    expect(Object.keys(STATUS_LABELS)).toHaveLength(9);
    expect(explainError("pdf_unreadable")).toContain("PDF");
    expect(explainError("some_unknown_code")).toBeNull();
  });
});
