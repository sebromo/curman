import { describe, expect, it } from "vitest";

import { applyInstitutionColor, contrastWithWhite } from "./branding";

describe("institution branding", () => {
  it("computes WCAG contrast against white", () => {
    expect(contrastWithWhite("#000000")).toBeCloseTo(21, 0);
    expect(contrastWithWhite("#ffffff")).toBeCloseTo(1, 5);
    expect(contrastWithWhite("#0b5c73")).toBeGreaterThan(7);
    expect(contrastWithWhite("blue")).toBeNull();
  });

  it("applies only accessible colours", () => {
    const root = document.createElement("div");
    expect(applyInstitutionColor("#003366", root)).toBe(true);
    expect(root.style.getPropertyValue("--cds-button-primary")).toBe("#003366");
    expect(applyInstitutionColor("#ffd700", root)).toBe(false); // yellow: white text unreadable
    expect(root.style.getPropertyValue("--cds-button-primary")).toBe("");
    expect(applyInstitutionColor(null, root)).toBe(false);
  });
});
