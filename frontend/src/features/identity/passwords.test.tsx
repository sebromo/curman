import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "@/app/App";
import { anonymousSession, mockApi, readyHealth, sessionFor } from "@/test/mockApi";

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

function bodyOf(init: RequestInit): unknown {
  return typeof init.body === "string" ? JSON.parse(init.body) : undefined;
}

describe("password flows", () => {
  it("shows the forgot-password link only when the deployment enables it", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "GET /api/v1/auth/options/": () => ({
        body: { password_reset_enabled: true, session_idle_seconds: 7200 },
      }),
    });
    renderAt("/login");
    expect(await screen.findByRole("link", { name: "¿Olvidó su contraseña?" })).toBeVisible();
  });

  it("requests a reset link without revealing whether the account exists", async () => {
    let sent: unknown;
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "POST /api/v1/auth/password-reset/": (init) => {
        sent = bodyOf(init);
        return { status: 204 };
      },
    });
    const user = userEvent.setup();
    renderAt("/forgot-password");
    await user.type(await screen.findByLabelText("Usuario"), "ana");
    await user.click(screen.getByRole("button", { name: "Enviar enlace" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/Si la cuenta existe/);
    expect(sent).toEqual({ username: "ana" });
  });

  it("refuses mismatched passwords before calling the API", async () => {
    const fetchMock = mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
    });
    const user = userEvent.setup();
    renderAt("/reset-password?uid=MQ&token=abc");
    await user.type(await screen.findByLabelText("Nueva contraseña"), "Strong-pass-123");
    await user.type(screen.getByLabelText("Confirmar nueva contraseña"), "Different-123");
    await user.click(screen.getByRole("button", { name: "Guardar contraseña" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Las contraseñas no coinciden.");
    expect(fetchMock.mock.calls.some(([path]) => path.includes("password-reset"))).toBe(false);
  });

  it("confirms a reset with the link's uid and token", async () => {
    let sent: unknown;
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "POST /api/v1/auth/password-reset/confirm/": (init) => {
        sent = bodyOf(init);
        return { status: 204 };
      },
    });
    const user = userEvent.setup();
    renderAt("/reset-password?uid=MQ&token=abc");
    await user.type(await screen.findByLabelText("Nueva contraseña"), "Strong-pass-123");
    await user.type(screen.getByLabelText("Confirmar nueva contraseña"), "Strong-pass-123");
    await user.click(screen.getByRole("button", { name: "Guardar contraseña" }));
    expect(await screen.findByRole("status")).toHaveTextContent("La contraseña se actualizó.");
    expect(sent).toEqual({ uid: "MQ", token: "abc", new_password: "Strong-pass-123" });
  });

  it("explains an incomplete reset link", async () => {
    mockApi({ "GET /api/v1/auth/session/": () => ({ body: anonymousSession }) });
    renderAt("/reset-password");
    expect(await screen.findByRole("alert")).toHaveTextContent("El enlace no es válido.");
  });

  it("lets a signed-in user change their password and shows server errors", async () => {
    let attempts = 0;
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
      "GET /api/v1/context/": () => ({
        body: { user: sessionFor().user, is_superuser: false, permissions: [], modules: [] },
      }),
      "GET /api/health/ready/": () => ({ body: readyHealth }),
      "POST /api/v1/auth/password/": () => {
        attempts += 1;
        return attempts === 1
          ? { status: 400, body: { current_password: ["La contraseña actual es incorrecta."] } }
          : { status: 204 };
      },
    });
    const user = userEvent.setup();
    renderAt("/account");
    await user.type(await screen.findByLabelText("Contraseña actual"), "wrong");
    await user.type(screen.getByLabelText("Nueva contraseña"), "Strong-pass-123");
    await user.type(screen.getByLabelText("Confirmar nueva contraseña"), "Strong-pass-123");
    await user.click(screen.getByRole("button", { name: "Cambiar contraseña" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "La contraseña actual es incorrecta.",
    );
    await user.click(screen.getByRole("button", { name: "Cambiar contraseña" }));
    expect(await screen.findByRole("status")).toHaveTextContent("La contraseña se cambió.");
  });
});
