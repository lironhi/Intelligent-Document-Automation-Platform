import { describe, expect, it } from "vitest";
import { activeFilters, cleanQuery, detectPeriod, isoDate, periodRange, periodText } from "./filters";

const today = new Date(2026, 11, 17); // 17 December 2026, local time

describe("period presets", () => {
  it("cover whole calendar periods", () => {
    expect(periodRange("month", today)).toEqual({ date_from: "2026-12-01", date_to: "2026-12-31" });
    expect(periodRange("quarter", today)).toEqual({ date_from: "2026-10-01", date_to: "2026-12-31" });
    expect(periodRange("year", today)).toEqual({ date_from: "2026-01-01", date_to: "2026-12-31" });
    expect(periodRange("quarter", new Date(2027, 0, 5))).toEqual({ date_from: "2026-11-01", date_to: "2027-01-31" });
  });

  it("are recognised from the dates they produce", () => {
    expect(detectPeriod({}, today)).toBe("all");
    expect(detectPeriod(periodRange("quarter", today), today)).toBe("quarter");
    expect(detectPeriod({ date_from: "2026-10-05" }, today)).toBe("custom");
  });

  it("uses the local calendar date", () => {
    expect(isoDate(new Date(2026, 0, 1, 0, 30))).toBe("2026-01-01");
  });
});

describe("active filters", () => {
  it("describe each filter in Hebrew and say what to clear", () => {
    const chips = activeFilters(
      { date_from: "2026-10-01", date_to: "2026-12-31", document_type: "invoice", file_type: "image", supplier: "tax:1" },
      { suppliers: [{ key: "tax:1", label: "ירקות השרון" }], sites: [], date_min: null, date_max: null },
    );
    expect(chips.map((c) => `${c.field}: ${c.value}`)).toEqual([
      "תקופה: 01/10/2026 – 31/12/2026",
      "סוג מסמך: חשבוניות",
      "סוג קובץ: תמונות",
      "ספק: ירקות השרון",
    ]);
    expect(chips[0]?.clear).toEqual(["date_from", "date_to"]);
  });

  it("open-ended ranges and empty values", () => {
    expect(periodText({ date_from: "2026-10-01" })).toBe("מ-01/10/2026");
    expect(cleanQuery({ supplier: "", site: "x", date_to: undefined })).toEqual({ site: "x" });
  });
});
