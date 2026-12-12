import { describe, expect, it } from "vitest";

import { createFormatters, localeFor } from "./format";

const SAMPLE = "2026-03-05T15:30:00Z";
const plain = (text: string) => text.replace(/[\u00a0\u202f]/g, " ");

describe("locale selection", () => {
  it("uses Colombian Spanish by default and for Spanish variants", () => {
    expect(localeFor("es")).toBe("es-CO");
    expect(localeFor("es-MX")).toBe("es-CO");
    expect(localeFor("unknown")).toBe("es-CO");
  });

  it("uses US English for English", () => {
    expect(localeFor("en")).toBe("en-US");
  });
});

describe("Spanish formatting", () => {
  const format = createFormatters("es");

  it("formats dates in the institutional time zone", () => {
    expect(format.date(SAMPLE)).toBe("5 de marzo de 2026");
    expect(plain(format.dateTime(SAMPLE))).toMatch(/^5\/03\/2026,? 10:30/);
  });

  it("keeps calendar dates on the same day (no time-zone shift)", () => {
    expect(format.day("2025-05-29")).toBe("29 de mayo de 2025");
    expect(format.day("2027-01-01")).toBe("1 de enero de 2027");
  });

  it("formats numbers, percentages and currency", () => {
    expect(format.number(1234567.89, { maximumFractionDigits: 2 })).toBe("1.234.567,89");
    expect(plain(format.percent(0.857))).toMatch(/^85,7 ?%$/);
    expect(plain(format.currency(2500000))).toMatch(/2\.500\.000/);
  });
});

describe("English formatting", () => {
  const format = createFormatters("en");

  it("formats dates in the institutional time zone", () => {
    expect(format.date(SAMPLE)).toBe("March 5, 2026");
    expect(plain(format.dateTime(SAMPLE))).toMatch(/^Mar 5, 2026,? 10:30/);
  });

  it("formats numbers, percentages and currency", () => {
    expect(format.number(1234567.89, { maximumFractionDigits: 2 })).toBe("1,234,567.89");
    expect(plain(format.percent(0.857))).toBe("85.7%");
    expect(plain(format.currency(2500000))).toMatch(/2,500,000/);
  });
});
