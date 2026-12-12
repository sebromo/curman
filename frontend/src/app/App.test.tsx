import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n, { LANGUAGE_STORAGE_KEY } from "@/shared/i18n";
import { anonymousSession, mockApi, readyHealth, sessionFor } from "@/test/mockApi";

import App from "./App";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

function renderApp(initialPath = "/") {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <App />
    </MemoryRouter>,
  );
}

describe("language switching", () => {
  it("starts in Spanish and switches the whole interface to English", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "GET /api/health/ready/": () => ({ body: readyHealth }),
    });
    const user = userEvent.setup();
    renderApp();

    expect(
      await screen.findByRole("heading", { name: "Gestión de calidad académica" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Iniciar sesión" })).toBeVisible();
    expect(screen.getByText(/1\.234\.567,89/)).toBeVisible();
    expect(document.documentElement.lang).toBe("es");

    await user.selectOptions(screen.getByLabelText("Idioma"), "en");

    expect(
      await screen.findByRole("heading", { name: "Academic quality management" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Sign in" })).toBeVisible();
    expect(screen.getByText(/1,234,567\.89/)).toBeVisible();
    expect(screen.getByText("1 evaluator")).toBeVisible();
    expect(screen.getByText("3 evaluators")).toBeVisible();
    expect(document.documentElement.lang).toBe("en");
    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe("en");
  });

  it("applies the stored language preference of a signed-in user", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: sessionFor("en") }),
      "GET /api/health/ready/": () => ({ body: readyHealth }),
    });
    renderApp();

    expect(await screen.findByText("Hello, Ana")).toBeVisible();
    expect(i18n.language).toBe("en");
    expect(screen.getByRole("button", { name: "Sign out" })).toBeVisible();
  });

  it("persists a signed-in user's language choice through the API", async () => {
    document.cookie = "csrftoken=token-abc";
    const fetchMock = mockApi({
      "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
      "GET /api/health/ready/": () => ({ body: readyHealth }),
      "PUT /api/v1/auth/language/": () => ({ body: sessionFor("en").user }),
    });
    const user = userEvent.setup();
    renderApp();
    await screen.findByText("Hola, Ana");

    await user.selectOptions(screen.getByLabelText("Idioma"), "en");

    expect(await screen.findByText("Hello, Ana")).toBeVisible();
    const call = fetchMock.mock.calls.find(([path]) => path === "/api/v1/auth/language/");
    const init = call?.[1] as RequestInit;
    expect(init.method).toBe("PUT");
    expect(init.body).toBe('{"preferred_language":"en"}');
    expect((init.headers as Record<string, string>)["X-CSRFToken"]).toBe("token-abc");
  });

  it("does not call the API when an anonymous visitor changes language", async () => {
    const fetchMock = mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "GET /api/health/ready/": () => ({ body: readyHealth }),
    });
    const user = userEvent.setup();
    renderApp();
    await screen.findByRole("heading", { name: "Gestión de calidad académica" });

    await user.selectOptions(screen.getByLabelText("Idioma"), "en");
    await screen.findByRole("heading", { name: "Academic quality management" });

    const paths = fetchMock.mock.calls.map(([path]) => path);
    expect(paths.some((path) => path.includes("/language/"))).toBe(false);
  });
});

describe("signing in", () => {
  it("signs in and shows the greeting", async () => {
    document.cookie = "csrftoken=token-abc";
    const fetchMock = mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "GET /api/health/ready/": () => ({ body: readyHealth }),
      "POST /api/v1/auth/login/": () => ({ body: sessionFor("es") }),
    });
    const user = userEvent.setup();
    renderApp("/login");

    await user.type(await screen.findByLabelText("Usuario"), "ana");
    await user.type(screen.getByLabelText("Contraseña"), "secret-password");
    await user.click(screen.getByRole("button", { name: "Ingresar" }));

    expect(await screen.findByText("Hola, Ana")).toBeVisible();
    const call = fetchMock.mock.calls.find(([path]) => path === "/api/v1/auth/login/");
    expect((call?.[1] as RequestInit).body).toBe('{"username":"ana","password":"secret-password"}');
  });

  it("shows the localized error returned by the backend", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
      "POST /api/v1/auth/login/": () => ({
        status: 400,
        body: { detail: "El nombre de usuario o la contraseña son incorrectos." },
      }),
    });
    const user = userEvent.setup();
    renderApp("/login");

    await user.type(await screen.findByLabelText("Usuario"), "ana");
    await user.type(screen.getByLabelText("Contraseña"), "wrong");
    await user.click(screen.getByRole("button", { name: "Ingresar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "El nombre de usuario o la contraseña son incorrectos.",
    );
  });

  it("validates required fields in the selected language without calling the API", async () => {
    const fetchMock = mockApi({
      "GET /api/v1/auth/session/": () => ({ body: anonymousSession }),
    });
    const user = userEvent.setup();
    renderApp("/login");

    await user.click(await screen.findByRole("button", { name: "Ingresar" }));
    expect(await screen.findByText("Ingrese su nombre de usuario.")).toBeVisible();
    expect(screen.getByText("Ingrese su contraseña.")).toBeVisible();

    await user.selectOptions(screen.getByLabelText("Idioma"), "en");
    await user.click(await screen.findByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your username.")).toBeVisible();

    await waitFor(() => {
      expect(fetchMock.mock.calls.every(([path]) => path === "/api/v1/auth/session/")).toBe(true);
    });
  });
});
