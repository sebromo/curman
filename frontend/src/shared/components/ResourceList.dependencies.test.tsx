import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import ResourceList from "./ResourceList";
import type { FieldDef } from "./ResourceList";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

const page = (results: Record<string, unknown>[], count = results.length) => ({
  body: { count, results },
});

const TYPES = "/api/v1/organization/unit-types/";
const ACTIVE_TYPES = `${TYPES}?is_active=true&limit=200`;

/** A unit form whose required "type" relation can be created in place. */
const typeField: FieldDef = {
  name: "type",
  label: "Tipo",
  type: "relation",
  required: true,
  endpoint: `${TYPES}?is_active=true`,
  create: {
    title: "Tipo de unidad",
    endpoint: TYPES,
    permission: "organization.add_unittype",
    fields: [
      { name: "code", label: "Código del tipo", type: "text", required: true },
      { name: "name", label: "Nombre del tipo", type: "text", required: true },
    ],
  },
  prerequisite: {
    label: "Tipos de unidad",
    to: "/institution/unit-types",
    permission: "organization.view_unittype",
  },
};

function renderList(routes: Parameters<typeof mockApi>[0], permissions: string[]) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(permissions, [moduleInfo("organization")]),
    }),
    "GET /api/v1/things/?limit=10&offset=0": () => page([]),
    ...routes,
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <ResourceList
            title="Unidades"
            endpoint="/api/v1/things/"
            createPermission="organization.add_organizationalunit"
            columns={[{ key: "name", label: "Nombre" }]}
            fields={[
              { name: "code", label: "Código", type: "text", required: true },
              typeField,
              { name: "parent", label: "Superior", type: "relation", endpoint: "/api/v1/units/" },
            ]}
          />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

const ADD_UNIT = "organization.add_organizationalunit";

/** Opens a relation field's list of choices once its options have loaded. */
async function openChoices(user: ReturnType<typeof userEvent.setup>, label: RegExp) {
  const field = await screen.findByRole("combobox", { name: label });
  await waitFor(() => expect(field).toBeEnabled());
  await user.click(field);
}
/** The JSON body of a mocked request (apiRequest always sends a string). */
const bodyOf = (init: RequestInit | undefined): Record<string, unknown> =>
  typeof init?.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : {};

const posts = (fetchMock: ReturnType<typeof mockApi>, path: string) =>
  fetchMock.mock.calls
    .filter(([p, init]) => p === path && init?.method === "POST")
    .map(([, init]) => bodyOf(init));

describe("ResourceList: required relations without choices", () => {
  it("shows the prerequisites instead of the form when nothing exists to choose", async () => {
    const user = userEvent.setup();
    renderList(
      {
        [`GET ${ACTIVE_TYPES}`]: () => page([]),
        [`GET ${TYPES}?limit=1`]: () => page([]),
        "GET /api/v1/units/?limit=200": () => page([]),
      },
      [ADD_UNIT, "organization.view_unittype"],
    );
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("Tipos de unidad")).toBeVisible();
    expect(within(dialog).getByText("Sin registros")).toBeVisible();
    expect(within(dialog).getByRole("link", { name: "Configurar" })).toHaveAttribute(
      "href",
      "/institution/unit-types",
    );
    // No form to fill in, so no save button; the optional "parent" does not block.
    await waitFor(() =>
      expect(within(dialog).queryByRole("button", { name: "Guardar" })).not.toBeInTheDocument(),
    );
    expect(within(dialog).queryByLabelText(/^Código/)).not.toBeVisible();
  });

  it("tells records that exist but are not eligible apart from missing ones", async () => {
    const user = userEvent.setup();
    renderList(
      {
        [`GET ${ACTIVE_TYPES}`]: () => page([]),
        [`GET ${TYPES}?limit=1`]: () => page([{ id: 1, name: "Antiguo" }], 1),
        "GET /api/v1/units/?limit=200": () => page([]),
      },
      [ADD_UNIT],
    );
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    expect(
      await screen.findByText("Hay registros, pero ninguno está activo o disponible"),
    ).toBeVisible();
    // Without permission to open the unit-type screen, no link is offered.
    expect(screen.queryByRole("link", { name: "Configurar" })).not.toBeInTheDocument();
  });

  it("says when the user may not see the related records", async () => {
    const user = userEvent.setup();
    renderList(
      {
        [`GET ${ACTIVE_TYPES}`]: () => ({ status: 403, body: { detail: "No." } }),
        "GET /api/v1/units/?limit=200": () => page([]),
      },
      [ADD_UNIT],
    );
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    expect(
      await screen.findByText("Requiere a alguien con permiso para configurarlo"),
    ).toBeVisible();
  });

  it("does not block an optional relation that has no choices", async () => {
    const user = userEvent.setup();
    renderList(
      {
        [`GET ${ACTIVE_TYPES}`]: () => page([{ id: 3, name: "Facultad" }]),
        "GET /api/v1/units/?limit=200": () => page([]),
      },
      [ADD_UNIT],
    );
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    await openChoices(user, /^Tipo/);
    expect(await screen.findByRole("option", { name: "Facultad" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Guardar" })).toBeVisible();
    expect(screen.queryByText("Sin registros")).not.toBeInTheDocument();
  });
});

describe("ResourceList: creating a related record from the form", () => {
  function contextualRoutes() {
    let created = false;
    return {
      [`GET ${ACTIVE_TYPES}`]: () => page(created ? [{ id: 5, name: "Facultad" }] : []),
      [`GET ${TYPES}?limit=1`]: () => page([]),
      "GET /api/v1/units/?limit=200": () => page([]),
      [`POST ${TYPES}`]: (init: RequestInit) => {
        const body = bodyOf(init);
        if (body.code === "bad code") {
          return { status: 400, body: { code: ["Use solo letras, números y guiones."] } };
        }
        created = true;
        return { status: 201, body: { id: 5, name: "Facultad" } };
      },
      "POST /api/v1/things/": () => ({ status: 201, body: { id: 9 } }),
    };
  }

  it("creates the related record, selects it and keeps what was typed", async () => {
    const user = userEvent.setup();
    const fetchMock = renderList(contextualRoutes(), [ADD_UNIT, "organization.add_unittype"]);
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    await user.type(await screen.findByLabelText(/^Código/), "FAC-ING");

    await user.click(await screen.findByRole("button", { name: "Nuevo registro: Tipo de unidad" }));
    expect(screen.getByRole("heading", { name: "Crear: Tipo de unidad" })).toBeVisible();
    expect(screen.getByLabelText(/^Código del tipo/)).toHaveFocus();
    await user.type(screen.getByLabelText(/^Código del tipo/), "faculty");
    await user.type(screen.getByLabelText(/^Nombre del tipo/), "Facultad");
    await user.click(screen.getByRole("button", { name: "Guardar" }));

    // Back on the original form: the new type is selected and the typed code is still there.
    expect(await screen.findByRole("heading", { name: "Crear: Unidades" })).toBeVisible();
    await waitFor(() =>
      expect(screen.getByRole("combobox", { name: /^Tipo/ })).toHaveValue("Facultad"),
    );
    expect(screen.getByLabelText(/^Código/)).toHaveValue("FAC-ING");
    expect(screen.getByRole("status", { hidden: true })).toHaveTextContent(
      "Tipo de unidad: registro creado y seleccionado.",
    );
    expect(posts(fetchMock, TYPES)).toEqual([{ code: "faculty", name: "Facultad" }]);

    await user.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() =>
      expect(posts(fetchMock, "/api/v1/things/")).toEqual([{ code: "FAC-ING", type: 5 }]),
    );
  });

  it("shows validation errors in the related form and going back keeps the original", async () => {
    const user = userEvent.setup();
    const fetchMock = renderList(contextualRoutes(), [ADD_UNIT, "organization.add_unittype"]);
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    await user.type(await screen.findByLabelText(/^Código/), "FAC-ING");
    await user.click(await screen.findByRole("button", { name: "Nuevo registro: Tipo de unidad" }));
    await user.type(screen.getByLabelText(/^Código del tipo/), "bad code");
    await user.type(screen.getByLabelText(/^Nombre del tipo/), "Facultad");
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Use solo letras, números y guiones.")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Volver" }));
    expect(screen.getByRole("heading", { name: "Crear: Unidades" })).toBeVisible();
    expect(screen.getByLabelText(/^Código/)).toHaveValue("FAC-ING");
    expect(screen.getByRole("combobox", { name: /^Tipo/ })).toHaveValue("");
    expect(posts(fetchMock, "/api/v1/things/")).toEqual([]);
  });

  it("offers creation only to users allowed to create the related record", async () => {
    const user = userEvent.setup();
    renderList(
      {
        [`GET ${ACTIVE_TYPES}`]: () => page([{ id: 3, name: "Facultad" }]),
        "GET /api/v1/units/?limit=200": () => page([]),
      },
      [ADD_UNIT],
    );
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    await openChoices(user, /^Tipo/);
    await screen.findByRole("option", { name: "Facultad" });
    expect(
      screen.queryByRole("button", { name: "Nuevo registro: Tipo de unidad" }),
    ).not.toBeInTheDocument();
  });
});
