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

const page = (results: Record<string, unknown>[]) => ({
  body: { count: results.length, results },
});

const contentField: FieldDef = {
  name: "contents",
  label: "Contenidos",
  type: "relations",
  endpoint: "/api/v1/content/",
  optionLabel: "title",
};

function renderList(routes: Parameters<typeof mockApi>[0]) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(["x.add_y", "x.change_y"], [moduleInfo("x")]),
    }),
    "GET /api/v1/content/?limit=200": () =>
      page([
        { id: 1, title: "Límites" },
        { id: 2, title: "Derivadas" },
      ]),
    ...routes,
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <ResourceList
            title="Indicadores"
            endpoint="/api/v1/things/"
            createPermission="x.add_y"
            columns={[{ key: "code", label: "Código" }]}
            fields={[{ name: "code", label: "Código", type: "text" }, contentField]}
            edit={{ fields: [contentField] }}
          />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

const sentBody = (fetchMock: ReturnType<typeof mockApi>, method: string, path: string) =>
  fetchMock.mock.calls.find(([p, init]) => p === path && init?.method === method)?.[1]?.body;

describe("ResourceList fields with several related records", () => {
  it("sends the chosen ids as a list", async () => {
    const user = userEvent.setup();
    const fetchMock = renderList({
      "GET /api/v1/things/?limit=10&offset=0": () => page([]),
      "POST /api/v1/things/": () => ({ status: 201, body: { id: 9 } }),
    });
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    await user.type(await screen.findByRole("textbox", { name: "Código" }), "1.1");
    await user.click(await screen.findByRole("combobox", { name: /Contenidos/ }));
    await user.click(await screen.findByRole("option", { name: "Derivadas" }));
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() =>
      expect(sentBody(fetchMock, "POST", "/api/v1/things/")).toBe(
        JSON.stringify({ code: "1.1", contents: [2] }),
      ),
    );
  });

  it("starts an edit from the stored ids and can clear them all", async () => {
    const user = userEvent.setup();
    const fetchMock = renderList({
      "GET /api/v1/things/?limit=10&offset=0": () => page([{ id: 4, code: "1.1", contents: [1] }]),
      "PATCH /api/v1/things/4/": () => ({ body: { id: 4 } }),
    });
    await user.click(await screen.findByRole("button", { name: "Editar" }));
    const field = await screen.findByRole("combobox", { name: /Contenidos/ });
    await user.click(field);
    const chosen = await screen.findByRole("option", { name: "Límites" });
    expect(chosen).toHaveAttribute("aria-selected", "true");
    await user.click(chosen);
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() =>
      expect(sentBody(fetchMock, "PATCH", "/api/v1/things/4/")).toBe(
        JSON.stringify({ contents: [] }),
      ),
    );
  });
});
