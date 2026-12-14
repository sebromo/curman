import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "@/app/App";
import { anonymousSession, mockApi, readyHealth, sessionFor, findAlert } from "@/test/mockApi";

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
    await user.type(await screen.findByLabelText("Usuario o correo electrónico"), "ana");
    await user.click(screen.getByRole("button", { name: "Enviar enlace" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/Si la cuenta existe/);
    expect(sent).toEqual({ username: "ana" });
  });

  it("refuses mismatched passwords before calling the API", async () => {
    const fetchMock = mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
    });
    const user = userEvent.setup();
    renderAt("/reset-password#uid=MQ&token=abc");
    await user.type(await screen.findByLabelText("Nueva contraseña"), "Strong-pass-123");
    await user.type(screen.getByLabelText("Confirmar nueva contraseña"), "Different-123");
    await user.click(screen.getByRole("button", { name: "Guardar contraseña" }));
    expect(await findAlert("Las contraseñas no coinciden.")).toBeVisible();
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
    renderAt("/reset-password#uid=MQ&token=abc");
    await user.type(await screen.findByLabelText("Nueva contraseña"), "Strong-pass-123");
    await user.type(screen.getByLabelText("Confirmar nueva contraseña"), "Strong-pass-123");
    await user.click(screen.getByRole("button", { name: "Guardar contraseña" }));
    expect(await screen.findByRole("status")).toHaveTextContent("La contraseña se actualizó.");
    expect(sent).toEqual({ uid: "MQ", token: "abc", new_password: "Strong-pass-123" });
  });

  it("explains an incomplete reset link", async () => {
    mockApi({ "GET /api/v1/auth/session/": () => ({ body: anonymousSession }) });
    renderAt("/reset-password");
    expect(await findAlert("El enlace no es válido.")).toBeVisible();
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
    expect(await findAlert("La contraseña actual es incorrecta.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Cambiar contraseña" }));
    expect(await screen.findByRole("status")).toHaveTextContent("La contraseña se cambió.");
  });

  it("activates an invitation with the token from the link's fragment", async () => {
    let sent: unknown;
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "GET /api/v1/auth/oidc/providers/": () => ({ body: [] }),
      "POST /api/v1/auth/invitation/accept/": (init) => {
        sent = bodyOf(init);
        return { status: 204 };
      },
    });
    const user = userEvent.setup();
    renderAt("/accept-invitation#token=tok_123");
    await user.type(await screen.findByLabelText("Nueva contraseña"), "Strong-pass-123");
    await user.type(screen.getByLabelText("Confirmar nueva contraseña"), "Strong-pass-123");
    await user.click(screen.getByRole("button", { name: "Crear contraseña" }));
    expect(await screen.findByRole("status")).toBeVisible();
    expect(sent).toEqual({ token: "tok_123", new_password: "Strong-pass-123" });
  });

  it("offers activation with a configured identity provider", async () => {
    let sent: unknown;
    const assign = vi.fn();
    // jsdom cannot navigate; only `assign` is read by the page.
    vi.stubGlobal("location", {
      assign,
      href: window.location.href,
      origin: window.location.origin,
    });
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "GET /api/v1/auth/oidc/providers/": () => ({
        body: [{ code: "inst", name: "Universidad", domains: [] }],
      }),
      "POST /api/v1/auth/oidc/inst/activate/": (init) => {
        sent = bodyOf(init);
        return { body: { redirect_url: "https://idp.example/authorize?x=1" } };
      },
    });
    const user = userEvent.setup();
    renderAt("/accept-invitation#token=tok_123");
    await user.click(await screen.findByRole("button", { name: "Activar con Universidad" }));
    expect(sent).toEqual({ token: "tok_123" });
    expect(assign).toHaveBeenCalledWith("https://idp.example/authorize?x=1");
  });

  it("verifies an e-mail address only after an explicit confirmation", async () => {
    let calls = 0;
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "POST /api/v1/auth/email/verify/": () => {
        calls += 1;
        return { status: 204 };
      },
    });
    const user = userEvent.setup();
    renderAt("/verify-email#token=tok_9");
    const button = await screen.findByRole("button", { name: "Confirmar correo" });
    expect(calls).toBe(0);
    await user.click(button);
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Su correo electrónico quedó verificado.",
    );
    expect(calls).toBe(1);
  });
});
