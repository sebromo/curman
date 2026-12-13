import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { statusTone } from "../status";
import StatusTag from "./StatusTag";

describe("StatusTag", () => {
  it("shows the translated label as text, not only a colour", () => {
    render(<StatusTag status="pending_validation" label="Pendiente de validación" />);
    expect(screen.getByText("Pendiente de validación")).toBeVisible();
  });

  it("maps record states to semantic tones and falls back to neutral", () => {
    expect(statusTone("published")).toBe("success");
    expect(statusTone("pending_validation")).toBe("warning");
    expect(statusTone("repealed")).toBe("danger");
    expect(statusTone("in_review")).toBe("review");
    expect(statusTone("something_new")).toBe("neutral");
    expect(statusTone(null)).toBe("neutral");
  });
});
