import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "@/app/App";
import { anonymousSession, findAlert, mockApi } from "@/test/mockApi";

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

const options = { password_reset_enabled: true, session_idle_seconds: 7200 };

describe("sign-in page", () => {
  it("is a split screen without the application shell, the form first", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "GET /api/v1/auth/options/": () => ({ body: options }),
      "GET /api/v1/auth/oidc/providers/": () => ({ body: [] }),
    });
    const { container } = renderAt("/login");
    const main = await screen.findByRole("main");
    expect(within(main).getByRole("heading", { level: 1 })).toHaveTextContent(
      "Le damos la bienvenida",
    );
    expect(within(main).getByLabelText("Usuario o correo electrónico")).toBeVisible();
    // No header or navigation; the visual panel comes after the form in reading order.
    expect(screen.queryByRole("banner")).toBeNull();
    expect(screen.queryByRole("navigation")).toBeNull();
    const aside = screen.getByRole("complementary", { name: "Presentación de CurMan" });
    expect(main.compareDocumentPosition(aside) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(aside).queryByRole("button")).toBeNull();
    expect(within(aside).queryByRole("textbox")).toBeNull();
    expect(container.querySelector(".cm-login")).not.toBeNull();
    // Without configured providers no alternative is offered.
    expect(await screen.findByRole("link", { name: "¿Olvidó su contraseña?" })).toBeVisible();
    expect(screen.queryByText("o")).toBeNull();
  });

  it("offers each configured institutional provider as a full-page sign-in", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "GET /api/v1/auth/options/": () => ({ body: options }),
      "GET /api/v1/auth/oidc/providers/": () => ({
        body: [{ code: "inst", name: "Universidad", domains: ["example.edu"] }],
      }),
    });
    renderAt("/login");
    const link = await screen.findByRole("link", { name: "Ingresar con Universidad" });
    expect(link).toHaveAttribute("href", "/api/v1/auth/oidc/inst/login/?next=%2F");
  });

  it("explains why a provider sign-in was refused", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "GET /api/v1/auth/options/": () => ({ body: options }),
      "GET /api/v1/auth/oidc/providers/": () => ({ body: [] }),
    });
    renderAt("/login?oidc_error=not_registered");
    expect(await findAlert(/no está vinculada a ninguna cuenta/)).toBeVisible();
  });

  it("reports a network failure and keeps password sign-in when options cannot load", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "GET /api/v1/auth/options/": () => ({ body: options }),
      "GET /api/v1/auth/oidc/providers/": () => ({ status: 500, body: {} }),
      // POST /api/v1/auth/login/ is not answered: the request fails like a network error.
    });
    const user = userEvent.setup();
    renderAt("/login");
    expect(await screen.findByText(/No fue posible cargar las demás opciones/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeVisible();
    await user.type(screen.getByLabelText("Usuario o correo electrónico"), "ana");
    await user.type(screen.getByLabelText("Contraseña"), "secret");
    await user.click(screen.getByRole("button", { name: "Ingresar" }));
    expect(await findAlert("No fue posible conectar con el servidor.")).toBeVisible();
  });
});
