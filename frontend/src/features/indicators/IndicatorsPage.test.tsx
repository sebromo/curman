import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import IndicatorsPage from "./IndicatorsPage";

afterEach(() => {
  vi.unstubAllGlobals();
});

const observation = {
  id: 8,
  definition: 5,
  definition_code: "completion-rate",
  definition_name: "Completion rate",
  period: "2026",
  responsible_unit: 4,
  unit_label: "Faculty",
  created_at: "2026-03-01T10:00:00Z",
  latest_revision: {
    id: 12,
    revision: 1,
    value: "80.0000",
    numerator: "24.0000",
    denominator: "30.0000",
    source: "Annual report",
    notes: "",
    created_by_label: "ana",
    created_at: "2026-03-01T10:00:00Z",
  },
};

describe("IndicatorsPage", () => {
  it("shows indicator results and loads their immutable revision history", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: sessionFor("en") }),
      "GET /api/v1/context/": () => ({
        body: contextFor(
          [
            "indicators.view_indicatordefinition",
            "indicators.add_indicatordefinition",
            "indicators.change_indicatordefinition",
            "indicators.publish_indicatordefinition",
            "indicators.view_indicatorobservation",
            "indicators.add_indicatorobservation",
            "indicators.change_indicatorobservation",
          ],
          [moduleInfo("indicators")],
        ),
      }),
      "GET /api/v1/indicators/definitions/?limit=10&offset=0": () => ({
        body: {
          count: 1,
          results: [
            {
              id: 5,
              code: "completion-rate",
              version: 1,
              name: "Completion rate",
              measurement_type: "percentage",
              responsible_unit_label: "Faculty",
              status: "published",
              is_current: true,
              observation_count: 1,
            },
          ],
        },
      }),
      "GET /api/v1/indicators/observations/?limit=10&offset=0": () => ({
        body: { count: 1, results: [observation] },
      }),
      "GET /api/v1/indicators/observations/8/revisions/?limit=10&offset=0": () => ({
        body: { count: 1, results: [observation.latest_revision] },
      }),
    });

    render(
      <MemoryRouter>
        <AuthProvider>
          <AccessProvider>
            <IndicatorsPage />
          </AccessProvider>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText("Completion rate · v1")).toBeVisible();
    expect(screen.getByText("80")).toBeVisible();
    await userEvent.click(await screen.findByRole("button", { name: "View history" }));
    expect(
      await screen.findByRole("heading", { name: "History for completion-rate · 2026" }),
    ).toBeVisible();
    expect(screen.getAllByText("Annual report").length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Record a correction" })).toBeVisible();
  });
});
