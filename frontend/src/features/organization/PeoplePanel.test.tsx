import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import PeoplePanel from "./PeoplePanel";

function bodyOf(init: RequestInit): Record<string, unknown> {
  if (typeof init.body !== "string") throw new Error("Expected a JSON request body");
  const parsed: unknown = JSON.parse(init.body);
  if (typeof parsed !== "object" || parsed === null) throw new Error("Expected an object");
  return { ...parsed };
}

const text = (body: Record<string, unknown>, key: string) => {
  const value = body[key];
  return typeof value === "string" ? value : "";
};

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

interface PersonRow {
  id: number;
  full_name: string;
  person_type: string;
  first_name: string;
  last_name: string;
  institutional_code: string;
  email: string;
  email_verified: boolean;
  is_active: boolean;
  positions: string[];
  account: {
    id: number;
    username: string;
    status: string;
    is_superuser: boolean;
    activation: { delivery_status: string } | null;
  } | null;
}

function setup(permissions: string[] = [], superuser = true, unlinked = 0, delivery = "sent") {
  const rows: PersonRow[] = [];
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(permissions, [moduleInfo("organization")], superuser),
    }),
    "GET /api/v1/auth/options/": () => ({
      body: { password_reset_enabled: true, session_idle_seconds: 1, session_absolute_seconds: 1 },
    }),
    "GET /api/v1/organization/units/?is_active=true&limit=200": () => ({
      body: { count: 1, results: [{ id: 3, name: "Facultad" }] },
    }),
    "GET /api/v1/users/?without_person=true&limit=1": () => ({
      body: { count: unlinked, results: [] },
    }),
    "GET /api/v1/users/?without_person=true&limit=10&offset=0": () => ({
      body: {
        count: unlinked,
        results: [{ id: 9, username: "admin", status: "active", is_superuser: true }],
      },
    }),
    "POST /api/v1/people/from-account/": () => ({ status: 201, body: {} }),
    "GET /api/v1/people/?limit=10&offset=0": () => ({
      body: { count: rows.length, results: rows },
    }),
    "POST /api/v1/people/": (init) => {
      const body = bodyOf(init);
      const email = text(body, "email");
      const created: PersonRow = {
        id: 1,
        full_name: `${text(body, "last_name")}, ${text(body, "first_name")}`,
        person_type: text(body, "person_type"),
        first_name: text(body, "first_name"),
        last_name: text(body, "last_name"),
        institutional_code: "",
        email,
        email_verified: false,
        is_active: true,
        positions: text(body, "appointment_position") ? ["Docente — Facultad"] : [],
        account:
          body.create_account === true
            ? {
                id: 5,
                username: email,
                status: "pending",
                is_superuser: false,
                activation: { delivery_status: delivery },
              }
            : null,
      };
      rows.push(created);
      return { status: 201, body: created };
    },
    "PATCH /api/v1/people/1/": (init) => {
      const body = bodyOf(init);
      const row = rows[0];
      if (row) {
        row.first_name = text(body, "first_name") || row.first_name;
        row.email = text(body, "email") || row.email;
      }
      return { body: row };
    },
    "POST /api/v1/people/1/deactivate/": () => {
      const row = rows[0];
      if (row) row.is_active = false;
      return { body: row };
    },
    "POST /api/v1/users/5/suspend/": () => {
      const row = rows[0];
      if (row?.account) row.account.status = "suspended";
      return { body: {} };
    },
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <PeoplePanel onChanged={() => undefined} />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

const called = (fetchMock: ReturnType<typeof setup>, path: string) =>
  fetchMock.mock.calls.filter(([p, init]) => p === path && init?.method === "POST");

describe("PeoplePanel", () => {
  it("creates a person with a pending account and reports the invitation", async () => {
    const user = userEvent.setup();
    const fetchMock = setup();
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    const dialog = await screen.findByRole("dialog");

    // No password is ever asked for: the person activates the account from the link.
    expect(within(dialog).queryByLabelText(/contraseña/i)).toBeNull();
    expect(within(dialog).queryByLabelText("Idioma de la cuenta")).toBeNull();
    await user.type(within(dialog).getByLabelText(/^Nombres/), "Ana");
    await user.type(within(dialog).getByLabelText(/^Apellidos/), "Pérez");
    await user.selectOptions(within(dialog).getByLabelText(/^Tipo de persona/), "teacher");
    await user.type(within(dialog).getByLabelText(/^Correo electrónico/), "ana@example.org");
    await user.click(within(dialog).getByText("¿Crear una cuenta para esta persona?"));
    expect(within(dialog).getByLabelText("Idioma de la cuenta")).toBeVisible();
    await user.click(within(dialog).getByRole("button", { name: "Guardar" }));

    expect(await screen.findByText("Pendiente")).toBeVisible();
    expect(screen.getByText(/Se envió el enlace de activación a ana@example.org/)).toBeVisible();
    const [created] = called(fetchMock, "/api/v1/people/");
    expect(created && bodyOf(created[1] ?? {})).toMatchObject({
      email: "ana@example.org",
      create_account: true,
    });
  });

  it("says plainly when no e-mail could be sent", async () => {
    const user = userEvent.setup();
    setup([], true, 0, "not_configured");
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText(/^Nombres/), "Ana");
    await user.type(within(dialog).getByLabelText(/^Apellidos/), "Pérez");
    await user.selectOptions(within(dialog).getByLabelText(/^Tipo de persona/), "teacher");
    await user.type(within(dialog).getByLabelText(/^Correo electrónico/), "ana@example.org");
    await user.click(within(dialog).getByText("¿Crear una cuenta para esta persona?"));
    await user.click(within(dialog).getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText(/no tiene correo configurado/)).toBeVisible();
  });

  it("keeps the person's and the account's status apart, each with a reason", async () => {
    const user = userEvent.setup();
    const fetchMock = setup();
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText(/^Nombres/), "Ana");
    await user.type(within(dialog).getByLabelText(/^Apellidos/), "Pérez");
    await user.selectOptions(within(dialog).getByLabelText(/^Tipo de persona/), "teacher");
    await user.type(within(dialog).getByLabelText(/^Correo electrónico/), "ana@example.org");
    await user.click(within(dialog).getByText("¿Crear una cuenta para esta persona?"));
    await user.click(within(dialog).getByRole("button", { name: "Guardar" }));
    await screen.findByText("Pendiente");

    await user.click(screen.getByRole("button", { name: "Suspender cuenta" }));
    const confirm = await screen.findByRole("dialog");
    await user.click(within(confirm).getByRole("button", { name: "Suspender cuenta" }));
    expect(called(fetchMock, "/api/v1/users/5/suspend/")).toHaveLength(0); // reason required
    await user.type(within(confirm).getByLabelText(/^Motivo/), "Licencia");
    await user.click(within(confirm).getByRole("button", { name: "Suspender cuenta" }));
    expect(await screen.findByText("Suspendida")).toBeVisible();
    const [suspend] = called(fetchMock, "/api/v1/users/5/suspend/");
    expect(suspend && bodyOf(suspend[1] ?? {})).toEqual({ reason: "Licencia" });

    await user.click(screen.getByRole("button", { name: "Desactivar persona" }));
    const personDialog = await screen.findByRole("dialog");
    await user.type(within(personDialog).getByLabelText(/^Motivo/), "Retiro");
    await user.click(within(personDialog).getByRole("button", { name: "Desactivar persona" }));
    expect(await screen.findByText("Inactiva")).toBeVisible();
    expect(screen.getByText("Suspendida")).toBeVisible();
    await waitFor(() => {
      expect(called(fetchMock, "/api/v1/people/1/deactivate/")).toHaveLength(1);
    });
  });

  it("edits the person's data, never the account's", async () => {
    const user = userEvent.setup();
    setup();
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText(/^Nombres/), "Ana");
    await user.type(within(dialog).getByLabelText(/^Apellidos/), "Pérez");
    await user.selectOptions(within(dialog).getByLabelText(/^Tipo de persona/), "teacher");
    await user.type(within(dialog).getByLabelText(/^Correo electrónico/), "ana@example.org");
    await user.click(within(dialog).getByRole("button", { name: "Guardar" }));
    await screen.findByText("Sin cuenta");

    await user.click(screen.getByRole("button", { name: "Editar" }));
    const editor = await screen.findByRole("dialog");
    const email = within(editor).getByLabelText(/^Correo electrónico/);
    expect(email).toHaveValue("ana@example.org");
    expect(within(editor).queryByText("¿Crear una cuenta para esta persona?")).toBeNull();
    await user.clear(email);
    await user.type(email, "ana.perez@example.org");
    await user.click(within(editor).getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("ana.perez@example.org")).toBeVisible();
  });

  it("offers no account options to someone who cannot manage accounts", async () => {
    const user = userEvent.setup();
    setup(["organization.view_person", "organization.add_person"], false);
    await user.click(await screen.findByRole("button", { name: "Crear" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByText("¿Crear una cuenta para esta persona?")).toBeNull();
    expect(screen.queryByRole("columnheader", { name: "Cuenta" })).toBeNull();
  });

  it("registers an account that belongs to no person with its person type and e-mail", async () => {
    const user = userEvent.setup();
    const fetchMock = setup([], true, 1);
    expect(await screen.findByText("Cuentas sin persona registrada")).toBeVisible();
    await user.click(await screen.findByRole("button", { name: "Registrar como persona" }));
    const dialog = await screen.findByRole("dialog");
    await user.selectOptions(within(dialog).getByLabelText(/^Tipo de persona/), "administrative");
    await user.type(within(dialog).getByLabelText(/^Correo electrónico/), "root@example.org");
    await user.click(within(dialog).getByRole("button", { name: "Guardar" }));
    await waitFor(() => {
      expect(called(fetchMock, "/api/v1/people/from-account/")).toHaveLength(1);
    });
    const [registered] = called(fetchMock, "/api/v1/people/from-account/");
    expect(registered && bodyOf(registered[1] ?? {})).toEqual({
      person_type: "administrative",
      email: "root@example.org",
      user: 9,
    });
  });
});
