import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import UnitTypesPanel from "./UnitTypesPanel";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function bodyRecord(init: RequestInit): Record<string, unknown> {
  if (typeof init.body !== "string") throw new Error("Expected a JSON request body");
  const parsed: unknown = JSON.parse(init.body);
  if (!isRecord(parsed)) throw new Error("Expected an object request body");
  return parsed;
}

function stringField(body: Record<string, unknown>, key: string): string {
  const value = body[key];
  return typeof value === "string" ? value : "";
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

function setup() {
  const rows: {
    id: number;
    code: string;
    name: string;
    name_en: string;
    is_active: boolean;
  }[] = [];
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(
        ["organization.view_unittype", "organization.add_unittype", "organization.change_unittype"],
        [moduleInfo("organization")],
      ),
    }),
    "GET /api/v1/organization/unit-types/?limit=25&offset=0": () => ({
      body: { count: rows.length, results: rows },
    }),
    "POST /api/v1/organization/unit-types/": (init) => {
      const body = bodyRecord(init);
      const created = {
        id: 1,
        code: stringField(body, "code"),
        name: stringField(body, "name"),
        name_en: stringField(body, "name_en"),
        is_active: true,
      };
      rows.push(created);
      return { status: 201, body: created };
    },
    "PATCH /api/v1/organization/unit-types/1/": (init) => {
      const body = bodyRecord(init);
      const first = rows[0];
      if (first) {
        if (typeof body.code === "string") first.code = body.code;
        if (typeof body.name === "string") first.name = body.name;
        if (typeof body.name_en === "string") first.name_en = body.name_en;
        if (typeof body.is_active === "boolean") first.is_active = body.is_active;
      }
      return { body: rows[0] };
    },
  });
  render(
    <AuthProvider>
      <AccessProvider>
        <UnitTypesPanel />
      </AccessProvider>
    </AuthProvider>,
  );
  return fetchMock;
}

describe("UnitTypesPanel", () => {
  it("creates, edits and deactivates organization-defined unit types", async () => {
    const user = userEvent.setup();
    const fetchMock = setup();
    expect(await screen.findByText(/Aún no hay tipos de unidad/)).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Crear tipo de unidad" }));
    await user.type(screen.getByLabelText("Código"), "school");
    await user.type(screen.getByLabelText("Nombre"), "School");
    await user.type(screen.getByLabelText("Nombre (inglés)"), "School");
    await user.click(screen.getByRole("button", { name: "Guardar tipo" }));
    expect((await screen.findAllByText("School")).length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Editar" }));
    const name = screen.getByLabelText("Nombre");
    await user.clear(name);
    await user.type(name, "Academic school");
    await user.click(screen.getByRole("button", { name: "Guardar tipo" }));
    expect(await screen.findByText("Academic school")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Desactivar" }));
    expect(await screen.findByText("Inactivo")).toBeVisible();
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([path, init]) =>
            path === "/api/v1/organization/unit-types/1/" &&
            init?.method === "PATCH" &&
            init.body === '{"is_active":false}',
        ),
      ).toBe(true);
    });
  });
});
