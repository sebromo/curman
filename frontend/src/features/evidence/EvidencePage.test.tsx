import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import EvidencePage from "./EvidencePage";

afterEach(() => {
  vi.unstubAllGlobals();
});

const E = "/api/v1/evidence";
const page = (results: unknown[]) => ({ body: { count: results.length, results } });
const item = {
  id: 3,
  name: "Acta del consejo",
  category_label: "Actas",
  confidentiality: "internal",
  valid_until: "2026-01-31",
  is_expired: true,
  version_count: 1,
};
const version = {
  id: 9,
  item: 3,
  number: 1,
  original_filename: "acta.pdf",
  verification_status: "unverified",
  uploaded_at: "2026-11-02T10:00:00Z",
};

function renderPage(reviews: unknown[]) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(
        ["evidence.view_evidenceitem", "evidence.verify_evidenceversion"],
        [moduleInfo("evidence")],
      ),
    }),
    [`GET ${E}/items/?limit=10&offset=0`]: () => page([item]),
    [`GET ${E}/versions/?limit=10&offset=0`]: () => page([version]),
    [`GET ${E}/versions/9/reviews/`]: () => ({ body: reviews }),
    [`POST ${E}/versions/9/verify/`]: () => ({
      body: { ...version, verification_status: "rejected" },
    }),
    [`GET ${E}/items/3/usages/`]: () => ({
      body: [
        {
          link_id: 1,
          version: 1,
          target_type: "quality_processes.requirement",
          target_id: 4,
          target_label: "Característica 12",
          purpose: "Soporte",
          linked_by: "ana",
          linked_at: "2026-11-03T10:00:00Z",
        },
      ],
    }),
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <EvidencePage />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

describe("EvidencePage", () => {
  it("shows category and expiry, and lists where an item is used", async () => {
    renderPage([]);
    const user = userEvent.setup();
    expect(await screen.findByText("Actas")).toBeVisible();
    expect(screen.getByText("Vencida")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Usos" }));
    expect(await screen.findByText("Característica 12")).toBeVisible();
  });

  it("rejects a version with notes and shows the review history", async () => {
    const fetchMock = renderPage([
      {
        id: 1,
        version: 9,
        decision: "verified",
        notes: "",
        actor_username: "luis",
        occurred_at: "2026-11-04T10:00:00Z",
      },
    ]);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Revisión" }));
    expect(await screen.findByText(/luis/)).toBeVisible();
    await user.type(screen.getByLabelText("Observaciones"), "Ilegible");
    await user.click(screen.getByRole("button", { name: "Rechazar" }));
    const call = fetchMock.mock.calls.find(([path]) => path === `${E}/versions/9/verify/`);
    expect(call?.[1]?.body).toBe(JSON.stringify({ approve: false, notes: "Ilegible" }));
  });
});
