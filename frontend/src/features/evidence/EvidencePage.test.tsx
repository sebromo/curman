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
  item_name: "Acta del consejo",
  number: 1,
  original_filename: "acta.pdf",
  verification_status: "unverified",
  uploaded_at: "2026-11-02T10:00:00Z",
};

function renderPage(
  reviews: unknown[],
  permissions = ["evidence.view_evidenceitem", "evidence.verify_evidenceversion"],
) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(permissions, [moduleInfo("evidence")]),
    }),
    [`GET ${E}/items/?limit=10&offset=0`]: () => page([item]),
    [`GET ${E}/versions/?limit=10&offset=0`]: () => page([version]),
    [`GET ${E}/versions/9/reviews/`]: () => ({ body: reviews }),
    [`POST ${E}/items/3/upload/`]: () => ({ status: 201, body: { ...version, id: 10 } }),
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
    expect(screen.getByText("Interna")).toBeVisible(); // translated, never the stored code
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

  it("refreshes the version list after an upload", async () => {
    document.cookie = "csrftoken=tok";
    const fetchMock = renderPage(
      [],
      ["evidence.view_evidenceitem", "evidence.add_evidenceversion"],
    );
    const user = userEvent.setup();
    const input = await screen.findByLabelText("Cargar versión");
    const versionLoads = () =>
      fetchMock.mock.calls.filter(([path]) => path === `${E}/versions/?limit=10&offset=0`).length;
    const before = versionLoads();
    await user.upload(input, new File(["%PDF-1.7"], "acta.pdf", { type: "application/pdf" }));
    await vi.waitFor(() => expect(versionLoads()).toBeGreaterThan(before));
  });
});
