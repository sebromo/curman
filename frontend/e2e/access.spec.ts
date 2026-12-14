import { expect, test } from "@playwright/test";

import { PASSWORD, SEEDED_PROCESS, signIn, storageState } from "./fixtures";
import { row, section } from "./ui";

/** Authentication, sessions and authorization as seen from the browser (scenarios 1 and 13). */

test.describe("signing in", () => {
  test("the form validates its fields and reports wrong credentials", async ({ page }) => {
    await page.goto("/login");
    await page.getByRole("button", { name: "Ingresar" }).click();
    await expect(page.getByText("Ingrese su usuario o correo electrónico.")).toBeVisible();
    await expect(page.getByText("Ingrese su contraseña.")).toBeVisible();

    await page.getByLabel("Usuario").fill("e2e-coord");
    await page.getByLabel("Contraseña", { exact: true }).fill("not-the-password");
    await page.getByRole("button", { name: "Ingresar" }).click();
    await expect(
      page.getByText("El nombre de usuario o la contraseña son incorrectos."),
    ).toBeVisible();
    await expect(page).toHaveURL(/\/login$/);
  });

  test("repeated failures lock the account, even with the right password", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Usuario").fill("e2e-lockout");
    for (let attempt = 0; attempt < 5; attempt += 1) {
      await page.getByLabel("Contraseña", { exact: true }).fill(`wrong-${String(attempt)}`);
      await page.getByRole("button", { name: "Ingresar" }).click();
      await expect(
        page.getByText("El nombre de usuario o la contraseña son incorrectos."),
      ).toBeVisible();
    }
    await page.getByLabel("Contraseña", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: "Ingresar" }).click();
    await expect(
      page.getByText("Demasiados intentos fallidos. Inténtelo más tarde."),
    ).toBeVisible();
    await expect(page).toHaveURL(/\/login$/);
  });

  test("a session survives a reload and ends at sign-out", async ({ page }) => {
    await signIn(page, "e2e-coord");
    await page.reload();
    await expect(page.getByRole("button", { name: "Cerrar sesión" })).toBeVisible();
    await page.getByRole("button", { name: "Cerrar sesión" }).click();
    await expect(page.getByRole("button", { name: "Cerrar sesión" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Iniciar sesión" })).toBeVisible();
    const session = await page.request.get("/api/v1/auth/session/");
    expect(await session.json()).toMatchObject({ authenticated: false });
    await page.goto("/quality");
    await expect(page).toHaveURL(/\/login$/);
  });
});

test.describe("authorization", () => {
  test("anonymous API calls are refused", async ({ request }) => {
    expect((await request.get("/api/v1/quality/processes/")).status()).toBe(403);
    expect((await request.get("/api/v1/evidence/items/")).status()).toBe(403);
  });

  test.describe("without the governance permission", () => {
    test.use({ storageState: storageState("contributor") });

    test("the section is hidden, blocked and refused by the API", async ({ page }) => {
      await page.goto("/");
      const nav = page.getByRole("navigation", { name: "Navegación principal" });
      await expect(nav.getByRole("link", { name: "Evidencias" })).toBeVisible();
      await expect(nav.getByRole("link", { name: "Comités y reuniones" })).toHaveCount(0);

      await page.goto("/governance");
      await expect(page.getByRole("heading", { name: "Acceso no disponible" })).toBeVisible();
      // Hiding the screen is not the protection: the backend refuses the data.
      expect((await page.request.get("/api/v1/governance/meetings/")).status()).toBe(403);
    });
  });

  test.describe("from another faculty", () => {
    test.use({ storageState: storageState("outsider") });

    test("processes outside the user's scope are neither listed nor readable", async ({ page }) => {
      await page.goto("/quality");
      const list = section(page, "Autoevaluación");
      await expect(list).toBeVisible();
      await expect(row(list, SEEDED_PROCESS)).toHaveCount(0);

      const ownerContext = await page
        .context()
        .browser()
        ?.newContext({ storageState: storageState("coordinator") });
      if (!ownerContext) throw new Error("no browser");
      const owned = await ownerContext.request.get(
        `/api/v1/quality/processes/?search=${encodeURIComponent(SEEDED_PROCESS)}`,
      );
      const body = (await owned.json()) as { results: { id: number }[] };
      const id = body.results[0]?.id;
      expect(id).toBeDefined();
      await ownerContext.close();

      const response = await page.request.get(`/api/v1/quality/processes/${String(id)}/`);
      expect([403, 404]).toContain(response.status());
    });
  });
});
