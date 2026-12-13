import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import RegulatoryPage from "./RegulatoryPage";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

const B = "/api/v1/regulatory";
const page = (results: unknown[]) => ({ body: { count: results.length, results } });

const instrument = {
  id: 7,
  citation: "CESU agreement 01 2025",
  official_name: "Por el cual se actualiza el Modelo de Acreditación en Alta Calidad",
  legal_status: "unverified",
  verification_status: "pending_validation",
};
const version = {
  id: 3,
  framework_name: "Modelo de acreditación - programas",
  label: "acuerdo-01-2025",
  status: "draft",
  verification_status: "pending_validation",
  effective_from: "2025-05-29",
  node_count: 12,
  pending_node_count: 12,
  publication_blockers: ["12 elementos de la estructura no alcanzan «Validado institucionalmente»"],
};
const rule = {
  id: 1,
  code: "cna-acreditacion-program-a01-2025",
  process_type_code: "cna-acreditacion",
  version_label: "cna-programas acuerdo-01-2025",
  source_label: "CESU agreement 01 2025",
  source_reference: "Art. 68",
  notes: "Aplicación gradual",
  notes_en: "",
  subject_kind: "program",
  applies_from: "2027-01-01",
  applies_until: null,
  effect: "mandatory",
  verification_status: "pending_validation",
  is_active: true,
};

function renderPage(permissions: string[], extra = {}) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(permissions, [moduleInfo("regulatory_framework", true, true)]),
    }),
    [`GET ${B}/instruments/?limit=10&offset=0`]: () => page([instrument]),
    [`GET ${B}/versions/?limit=10&offset=0`]: () => page([version]),
    [`GET ${B}/rules/?limit=10&offset=0`]: () => page([rule]),
    [`GET ${B}/imports/?limit=10&offset=0`]: () => page([]),
    [`GET ${B}/process-types/?limit=200`]: () =>
      page([{ id: 1, code: "cna-acreditacion", name: "Acreditación", name_en: "Accreditation" }]),
    ...extra,
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <RegulatoryPage />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

describe("RegulatoryPage", () => {
  it("shows verification status and hides validation from read-only users", async () => {
    renderPage(["regulatory_framework.view_frameworkversion"]);
    expect(await screen.findByText(instrument.official_name)).toBeVisible();
    expect(screen.getByRole("note")).toHaveTextContent("no es un requisito oficial");
    expect(screen.getAllByText("Pendiente de validación").length).toBeGreaterThan(0);
    expect(await screen.findByText("29 de mayo de 2025")).toBeVisible();
    expect(screen.getByText(version.publication_blockers[0] ?? "")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Validar" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Publicar" })).not.toBeInTheDocument();
  });

  it("requires a justification and posts the validation decision", async () => {
    document.cookie = "csrftoken=tok";
    const fetchMock = renderPage(
      ["regulatory_framework.view_frameworkversion", "regulatory_framework.validate_content"],
      {
        [`POST ${B}/instruments/7/verify/`]: () => ({ body: { id: 1 } }),
      },
    );
    const user = userEvent.setup();
    const row = (await screen.findByText(instrument.official_name)).closest("tr");
    if (!(row instanceof HTMLElement)) throw new Error("row not found");
    await user.click(await within(row).findByRole("button", { name: "Validar" }));

    // Official verification needs its own permission.
    expect(screen.queryByRole("option", { name: "Verificado oficialmente" })).toBeNull();
    await user.selectOptions(
      screen.getByLabelText("Nuevo estado de verificación"),
      "institutionally_validated",
    );
    await user.type(screen.getByLabelText("Justificación"), "Cotejado con el Diario Oficial");
    await user.click(
      within(screen.getByRole("region", { name: /Cambiar verificación/ })).getByRole("button", {
        name: "Validar",
      }),
    );

    const call = fetchMock.mock.calls.find(([path]) => path === `${B}/instruments/7/verify/`);
    expect(call).toBeDefined();
    const body = call?.[1]?.body;
    expect(typeof body === "string" ? JSON.parse(body) : null).toEqual({
      to_status: "institutionally_validated",
      notes: "Cotejado con el Diario Oficial",
    });
  });

  it("presents applicability results as provisional when they rely on unvalidated content", async () => {
    renderPage(["regulatory_framework.view_frameworkversion"], {
      [`GET ${B}/rules/resolve/?process_type=cna-acreditacion&reference_date=2027-02-01&subject_kind=program&include_unvalidated=true`]:
        () => ({
          body: {
            outcome: "resolved",
            version,
            effect: "mandatory",
            decisive_rules: [rule],
            options: [],
            considered: [rule],
            excluded: [],
            provisional: true,
            interpretive: false,
            pinned_version_id: null,
            pinned_differs: null,
            warnings: ["source_legal_status_unverified"],
            as_of: "2027-03-01",
          },
        }),
    });
    const user = userEvent.setup();
    await screen.findByRole("option", { name: "Acreditación" });
    await user.selectOptions(screen.getByLabelText("Tipo de proceso"), "cna-acreditacion");
    await user.type(screen.getByLabelText("Fecha de referencia (radicación)"), "2027-02-01");
    await user.click(screen.getByLabelText("Incluir contenido no validado (vista previa)"));
    await user.click(screen.getByRole("button", { name: "Consultar" }));

    expect(await screen.findByText("Versión determinada")).toBeVisible();
    expect(screen.getByText(/Resultado provisional/)).toBeVisible();
    expect(screen.getByText(/estado jurídico de alguna norma fuente/)).toBeVisible();
    expect(screen.getByText(/acuerdo-01-2025/, { selector: "p" })).toBeVisible();
  });
  it("lists stored copies with their checksum and records a justified verification", async () => {
    document.cookie = "csrftoken=tok";
    const doc = {
      id: 5,
      instrument: 7,
      original_filename: "acuerdo-01-2025.pdf",
      content_type: "application/pdf",
      size: 1024,
      sha256: "a".repeat(64),
      access_kind: "official_publisher",
      is_official_copy: true,
      publisher: "Diario Oficial",
      source_url: "",
      accessed_on: "2026-06-01",
      notes: "",
      uploaded_by: 2,
      uploaded_by_name: "Luis",
      uploaded_at: "2026-06-01T10:00:00Z",
      verified_by: null,
      verified_by_name: null,
      verified_at: null,
      verification_notes: "",
    };
    const detail = {
      ...instrument,
      issuing_authority: "CESU",
      source_kind: "official_instrument",
      sources: [],
      documents: [doc],
      outgoing_relations: [],
      incoming_relations: [],
    };
    const fetchMock = renderPage(
      ["regulatory_framework.view_frameworkversion", "regulatory_framework.validate_content"],
      {
        [`GET ${B}/instruments/7/`]: () => ({ body: detail }),
        [`POST ${B}/documents/5/verify/`]: () => ({
          body: {
            ...doc,
            verified_by: 1,
            verified_by_name: "Ana",
            verified_at: "2026-06-02T10:00:00Z",
            verification_notes: "Texto completo cotejado",
          },
        }),
      },
    );
    const user = userEvent.setup();
    const row = (await screen.findByText(instrument.official_name)).closest("tr");
    if (!(row instanceof HTMLElement)) throw new Error("row not found");
    await user.click(within(row).getByRole("button", { name: "Procedencia" }));

    expect(await screen.findByText(`SHA-256: ${doc.sha256}`)).toBeVisible();
    expect(screen.getByText("Sin verificar.")).toBeVisible();
    // Without the view permission for source documents, the file is not offered for download.
    expect(screen.queryByRole("link", { name: doc.original_filename })).toBeNull();
    // Uploading needs its own permission.
    expect(screen.queryByRole("button", { name: "Cargar copia" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Verificar copia" }));
    await user.type(
      screen.getByLabelText("Qué se cotejó (texto completo, fechas, vigencia)"),
      "Texto completo cotejado",
    );
    await user.click(screen.getByRole("button", { name: "Verificar copia" }));

    expect(await screen.findByText(/Verificada por Ana/)).toBeVisible();
    const call = fetchMock.mock.calls.find(([path]) => path === `${B}/documents/5/verify/`);
    const body = call?.[1]?.body;
    expect(typeof body === "string" ? JSON.parse(body) : null).toEqual({
      notes: "Texto completo cotejado",
    });
  });
});
