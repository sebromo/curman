import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import { ApiError } from "@/shared/api/client";

import ResourceList from "./ResourceList";
import type { FieldDef } from "./ResourceList";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

const page = (results: Record<string, unknown>[], count = results.length) => ({
  body: { count, results },
});

function setup(
  routes: Parameters<typeof mockApi>[0],
  permissions: string[] = ["x.add_y"],
  onChanged?: () => void,
  fields: FieldDef[] = [{ name: "name", label: "Nombre", type: "text", required: true }],
) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({ body: contextFor(permissions, [moduleInfo("x")]) }),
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
            columns={[
              { key: "name", label: "Nombre" },
              { key: "is_active", label: "Activo" },
            ]}
            fields={fields}
            onChanged={onChanged}
          />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

describe("ResourceList", () => {
  it("shows loading, rows and translated booleans", async () => {
    setup({
      "GET /api/v1/things/?limit=10&offset=0": () =>
        page([{ id: 1, name: "Facultad", is_active: true }]),
    });
    expect(screen.getByRole("status")).toHaveTextContent("Cargando");
    expect(await screen.findByText("Facultad")).toBeVisible();
    expect(screen.getByText("Sí")).toBeVisible();
    expect(screen.getByText("1 registro")).toBeVisible();
  });

  it("shows an empty state", async () => {
    setup({ "GET /api/v1/things/?limit=10&offset=0": () => page([]) });
    expect(await screen.findByText("No hay registros.")).toBeVisible();
  });

  it("shows the backend error when loading fails", async () => {
    setup({
      "GET /api/v1/things/?limit=10&offset=0": () => ({
        status: 403,
        body: { detail: "Prohibido" },
      }),
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Prohibido");
  });

  it("searches on the server and resets pagination", async () => {
    const fetchMock = setup({
      "GET /api/v1/things/?limit=10&offset=0": () => page([{ id: 1, name: "A" }], 30),
      "GET /api/v1/things/?limit=10&offset=10": () => page([{ id: 2, name: "B" }], 30),
      "GET /api/v1/things/?limit=10&offset=0&search=zzz": () => page([]),
    });
    const user = userEvent.setup();
    await screen.findByText("A");
    await user.click(screen.getByRole("button", { name: "Siguiente" }));
    expect(await screen.findByText("B")).toBeVisible();
    await user.type(screen.getByRole("searchbox", { name: "Buscar" }), "zzz");
    expect(await screen.findByText("No hay registros.")).toBeVisible();
    expect(
      fetchMock.mock.calls.some(
        ([path]) => path === "/api/v1/things/?limit=10&offset=0&search=zzz",
      ),
    ).toBe(true);
  });

  it("creates a record and reloads, showing server validation errors", async () => {
    document.cookie = "csrftoken=tok";
    let attempts = 0;
    const fetchMock = setup({
      "GET /api/v1/things/?limit=10&offset=0": () => page([]),
      "POST /api/v1/things/": () => {
        attempts += 1;
        return attempts === 1
          ? { status: 400, body: { name: ["Este campo es obligatorio."] } }
          : { status: 201, body: { id: 5 } };
      },
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    await user.type(screen.getByLabelText(/^Nombre/), "Nueva");
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    // The message is shown next to its field; the summary points to the marked fields.
    expect(await screen.findByText("Este campo es obligatorio.")).toBeVisible();
    expect(screen.getByLabelText(/^Nombre/)).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("Revise los campos marcados.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => {
      expect(screen.queryByLabelText(/^Nombre/)).not.toBeInTheDocument();
    });
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
    expect(post?.[1]?.body).toBe('{"name":"Nueva"}');
  });

  it("ticks a checkbox by default when creating, and sends it unticked when cleared", async () => {
    document.cookie = "csrftoken=tok";
    const fetchMock = setup(
      {
        "GET /api/v1/things/?limit=10&offset=0": () => page([]),
        "POST /api/v1/things/": () => ({ status: 201, body: { id: 5 } }),
      },
      undefined,
      undefined,
      [
        { name: "name", label: "Nombre", type: "text", required: true },
        { name: "reviewed", label: "Revisado", type: "checkbox", checkedByDefault: true },
      ],
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    expect(screen.getByRole("checkbox", { name: "Revisado" })).toBeChecked();
    await user.type(screen.getByLabelText(/^Nombre/), "Nueva");
    await user.click(screen.getByText("Revisado"));
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
      expect(post?.[1]?.body).toBe('{"name":"Nueva","reviewed":false}');
    });
  });

  it("tells the parent only when a record was created", async () => {
    document.cookie = "csrftoken=tok";
    const onChanged = vi.fn();
    let attempts = 0;
    setup(
      {
        "GET /api/v1/things/?limit=10&offset=0": () => page([]),
        "POST /api/v1/things/": () => {
          attempts += 1;
          return attempts === 1
            ? { status: 400, body: { name: ["Ya existe."] } }
            : { status: 201, body: { id: 5 } };
        },
      },
      ["x.add_y"],
      onChanged,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    await user.type(screen.getByLabelText(/^Nombre/), "Nueva");
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    await screen.findByText("Ya existe.");
    expect(onChanged).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  });

  it("marks required fields and checks them before calling the API", async () => {
    document.cookie = "csrftoken=tok";
    const fetchMock = setup({ "GET /api/v1/things/?limit=10&offset=0": () => page([]) });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    expect(screen.getByText("Los campos marcados con * son obligatorios.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Este campo es obligatorio.")).toBeVisible();
    expect(screen.getByLabelText(/^Nombre/)).toHaveAttribute("aria-invalid", "true");
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  });

  it("hides the create form without permission", async () => {
    setup({ "GET /api/v1/things/?limit=10&offset=0": () => page([]) }, []);
    await screen.findByText("No hay registros.");
    expect(screen.queryByRole("button", { name: "Crear" })).not.toBeInTheDocument();
  });

  it("loads existing relation choices", async () => {
    const user = userEvent.setup();
    const fetchMock = setupRelation([{ id: 8, name: "Program" }]);
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    const choice = await screen.findByRole("combobox", { name: /^Tipo/ });
    await waitFor(() => expect(choice).toBeEnabled());
    await user.click(choice);
    expect(await screen.findByRole("option", { name: "Program" })).toBeVisible();
    expect(choice).toBeRequired();
    expect(
      fetchMock.mock.calls.some(
        ([path]) => path === "/api/v1/organization/unit-types/?is_active=true&limit=200",
      ),
    ).toBe(true);
  });
});

function setupRelation(results: Record<string, unknown>[]) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(["organization.add_organizationalunit"], [moduleInfo("organization")]),
    }),
    "GET /api/v1/things/?limit=10&offset=0": () => page([]),
    "GET /api/v1/organization/unit-types/?is_active=true&limit=200": () => page(results),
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
              {
                name: "type",
                label: "Tipo",
                type: "relation",
                required: true,
                endpoint: "/api/v1/organization/unit-types/?is_active=true",
                emptyMessage: "Configure tipos de unidad antes de crear una unidad.",
              },
            ]}
          />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

describe("ResourceList row actions", () => {
  it("asks for confirmation before running a sensitive action", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
      "GET /api/v1/context/": () => ({ body: contextFor([], [moduleInfo("x")]) }),
      "GET /api/v1/things/?limit=10&offset=0": () => page([{ id: 1, name: "Modelo A" }]),
    });
    const run = vi.fn(() => Promise.resolve());
    render(
      <MemoryRouter>
        <AuthProvider>
          <AccessProvider>
            <ResourceList
              title="Modelos"
              endpoint="/api/v1/things/"
              columns={[{ key: "name", label: "Nombre" }]}
              rowActions={[
                {
                  label: "Publicar",
                  confirm: (row) => `¿Publicar ${String(row.name)}?`,
                  run,
                },
              ]}
            />
          </AccessProvider>
        </AuthProvider>
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Publicar" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("¿Publicar Modelo A?")).toBeVisible();
    expect(run).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole("button", { name: "Cancelar" }));
    expect(run).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Publicar" }));
    const again = await screen.findByRole("dialog");
    await user.click(within(again).getByRole("button", { name: "Publicar" }));
    expect(run).toHaveBeenCalledTimes(1);
  });
});

describe("ResourceList refused actions", () => {
  it("shows the backend's reason and keeps the list on screen", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
      "GET /api/v1/context/": () => ({ body: contextFor([], [moduleInfo("x")]) }),
      "GET /api/v1/things/?limit=10&offset=0": () => page([{ id: 1, name: "Plan A" }]),
    });
    const onChanged = vi.fn();
    const run = vi.fn(() =>
      Promise.reject(new ApiError(400, "Un plan requiere al menos una acción.")),
    );
    render(
      <MemoryRouter>
        <AuthProvider>
          <AccessProvider>
            <ResourceList
              title="Planes"
              endpoint="/api/v1/things/"
              columns={[{ key: "name", label: "Nombre" }]}
              rowActions={[{ label: "Activar", run }]}
              onChanged={onChanged}
            />
          </AccessProvider>
        </AuthProvider>
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Activar" }));
    expect(await screen.findByText("Un plan requiere al menos una acción.")).toBeVisible();
    expect(screen.getByRole("cell", { name: "Plan A" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Activar" })).toBeVisible();
    expect(onChanged).not.toHaveBeenCalled();
  });
});

describe("ResourceList action input", () => {
  it("asks for the declared value and passes it to the action", async () => {
    const run = vi.fn(() => Promise.resolve());
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
      "GET /api/v1/context/": () => ({ body: contextFor([], [moduleInfo("x")]) }),
      "GET /api/v1/things/?limit=10&offset=0": () => page([{ id: 1, name: "Reunión" }]),
    });
    render(
      <MemoryRouter>
        <AuthProvider>
          <AccessProvider>
            <ResourceList
              title="Cosas"
              endpoint="/api/v1/things/"
              columns={[{ key: "name", label: "Nombre" }]}
              rowActions={[
                {
                  label: "Cancelar reunión",
                  danger: true,
                  input: { label: "Motivo", required: true, type: "textarea" },
                  run,
                },
              ]}
            />
          </AccessProvider>
        </AuthProvider>
      </MemoryRouter>,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Cancelar reunión" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Cancelar reunión" });
    await userEvent.click(confirm);
    expect(run).not.toHaveBeenCalled(); // required value missing
    await userEvent.type(within(dialog).getByLabelText("Motivo *"), "Falta de quórum");
    await userEvent.click(confirm);
    await waitFor(() =>
      expect(run).toHaveBeenCalledWith({ id: 1, name: "Reunión" }, "Falta de quórum"),
    );
  });
});
