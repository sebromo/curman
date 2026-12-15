import { render, screen, waitFor } from "@testing-library/react";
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
});

const page = (results: Record<string, unknown>[], count = results.length) => ({
  body: { count, results },
});

const TYPES = "/api/v1/organization/unit-types/";
const FIRST_PAGE = `${TYPES}?limit=200`;
const typeField: FieldDef = {
  name: "type",
  label: "Tipo",
  type: "relation",
  required: true,
  endpoint: TYPES,
};

function renderList(routes: Parameters<typeof mockApi>[0]) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(["x.add_y", "x.change_y"], [moduleInfo("x")]),
    }),
    ...routes,
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <ResourceList
            title="Unidades"
            endpoint="/api/v1/things/"
            createPermission="x.add_y"
            columns={[{ key: "name", label: "Nombre" }]}
            fields={[{ name: "name", label: "Nombre", type: "text" }, typeField]}
            edit={{ fields: [{ name: "name", label: "Nombre", type: "text" }, typeField] }}
          />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

const typeChoice = () => screen.findByRole("combobox", { name: /^Tipo/ });

describe("ResourceList relation fields", () => {
  it("searches the server when the first page does not hold every record", async () => {
    const user = userEvent.setup();
    const fetchMock = renderList({
      "GET /api/v1/things/?limit=10&offset=0": () => page([]),
      // 250 types exist; the first page holds only some of them.
      [`GET ${FIRST_PAGE}`]: () => page([{ id: 1, name: "Facultad" }], 250),
      [`GET ${TYPES}?search=Instituto&limit=200`]: () =>
        page([{ id: 230, name: "Instituto de investigación" }], 1),
      "POST /api/v1/things/": () => ({ status: 201, body: { id: 9 } }),
    });
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    const field = await typeChoice();
    await waitFor(() => expect(field).toBeEnabled());
    await user.type(field, "Instituto");
    await user.click(await screen.findByRole("option", { name: "Instituto de investigación" }));
    expect(field).toHaveValue("Instituto de investigación");

    await user.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.find(
          ([path, init]) => path === "/api/v1/things/" && init?.method === "POST",
        )?.[1]?.body,
      ).toBe(JSON.stringify({ type: 230 })),
    );
  });

  it("filters the first page without asking the server when it holds every record", async () => {
    const user = userEvent.setup();
    const fetchMock = renderList({
      "GET /api/v1/things/?limit=10&offset=0": () => page([]),
      [`GET ${FIRST_PAGE}`]: () =>
        page([
          { id: 1, name: "Facultad" },
          { id: 2, name: "Departamento" },
        ]),
    });
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    const field = await typeChoice();
    await waitFor(() => expect(field).toBeEnabled());
    await user.type(field, "depa");
    expect(await screen.findByRole("option", { name: "Departamento" })).toBeVisible();
    expect(screen.queryByRole("option", { name: "Facultad" })).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([path]) => path.includes("search="))).toBe(false);
  });

  it("keeps a related record beyond the first page when editing", async () => {
    const user = userEvent.setup();
    const fetchMock = renderList({
      "GET /api/v1/things/?limit=10&offset=0": () => page([{ id: 4, name: "Unidad", type: 230 }]),
      [`GET ${FIRST_PAGE}`]: () => page([{ id: 1, name: "Facultad" }], 250),
      [`GET ${TYPES}230/`]: () => ({ body: { id: 230, name: "Instituto de investigación" } }),
      "PATCH /api/v1/things/4/": () => ({ body: { id: 4 } }),
    });
    await user.click(await screen.findByRole("button", { name: "Editar" }));
    await waitFor(async () => expect(await typeChoice()).toHaveValue("Instituto de investigación"));

    await user.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() =>
      expect(fetchMock.mock.calls.find(([, init]) => init?.method === "PATCH")?.[1]?.body).toBe(
        JSON.stringify({ name: "Unidad", type: 230 }),
      ),
    );
  });
});
