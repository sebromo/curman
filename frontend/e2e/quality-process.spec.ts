import { expect, test } from "@playwright/test";

import { storageState, unique } from "./fixtures";
import { choose, row, section } from "./ui";
import type { Page } from "@playwright/test";

async function processId(page: Page, name: string): Promise<string> {
  const response = await page.request.get(
    `/api/v1/quality/processes/?search=${encodeURIComponent(name)}`,
  );
  const body = (await response.json()) as { results: { id: number }[] };
  return String(body.results[0]?.id ?? "");
}

/**
 * Scenario 2 (browser part): a coordinator creates a self-evaluation process with its scope and
 * dates, finds it again after a reload, and starts its lifecycle. Users of another faculty never
 * see it.
 */
test.describe.configure({ mode: "serial" });

const NAME = `Autoevaluación Facultad de Ingeniería ${unique()}`;

test.describe("as the coordinator", () => {
  test.use({ storageState: storageState("coordinator") });

  test("creates a self-evaluation process through the wizard", async ({ page }) => {
    await page.goto("/quality");
    await page.getByRole("button", { name: "Crear proceso de calidad" }).click();
    const wizard = section(page, "Crear proceso de calidad");

    await wizard.getByLabel("Nombre").fill(NAME);
    await wizard.getByLabel("Sujeto").selectOption("institution");
    await choose(wizard.getByLabel("Unidad responsable"), "Facultad de Ingeniería");
    await choose(wizard.getByLabel("Periodo académico principal"), "2026");
    await wizard.getByRole("button", { name: "Continuar" }).click();

    await wizard.getByLabel("Inicio previsto del proceso").fill("2026-02-01");
    await wizard.getByLabel("Fin previsto del proceso").fill("2026-11-30");
    await wizard.getByLabel("Inicio del periodo de observación").fill("2021-01-01");
    await wizard.getByLabel("Fin del periodo de observación").fill("2025-12-31");
    await wizard.getByRole("button", { name: "Continuar" }).click();

    await expect(wizard).toContainText("No hay procesos cerrados o archivados");
    await wizard.getByRole("button", { name: "Crear proceso" }).click();

    const detail = section(page, NAME);
    await expect(detail).toBeVisible();
    await expect(detail).toContainText("Borrador");
    await expect(detail).toContainText("Facultad de Ingeniería");
  });

  test("finds the process with its data after a reload and moves it forward", async ({ page }) => {
    await page.goto("/quality");
    const listed = row(section(page, "Autoevaluación"), NAME);
    await expect(listed).toContainText("Borrador");
    await expect(listed).toContainText("Institución");
    await listed.getByRole("button", { name: "Abrir" }).click();

    const detail = section(page, NAME);
    await expect(detail.getByLabel("Inicio del periodo de observación")).toHaveValue("2021-01-01");
    await expect(detail.getByLabel("Fin previsto del proceso")).toHaveValue("2026-11-30");

    // An observation window that ends before it starts: the browser flags the field, and the
    // backend refuses the same value when it is sent directly.
    const end = detail.getByLabel("Fin del periodo de observación");
    await end.fill("2020-01-01");
    await detail.getByRole("button", { name: "Guardar" }).click();
    expect(await end.evaluate((el) => (el as HTMLInputElement).validity.rangeUnderflow)).toBe(true);
    const id = new URL(page.url()).searchParams.get("process") ?? (await processId(page, NAME));
    const csrf = (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
    const refused = await page.request.patch(`/api/v1/quality/processes/${id}/`, {
      data: { observation_end: "2020-01-01" },
      headers: { "X-CSRFToken": csrf },
    });
    expect(refused.status()).toBe(400);
    await page.reload();
    await row(section(page, "Autoevaluación"), NAME).getByRole("button", { name: "Abrir" }).click();
    await expect(section(page, NAME).getByLabel("Fin del periodo de observación")).toHaveValue(
      "2025-12-31",
    );

    const forward = section(page, NAME).getByRole("button", { name: "Pasar a «Planeación»" });
    await forward.click();
    await expect(section(page, NAME)).toContainText("Planeación");
    await page.reload();
    await expect(row(section(page, "Autoevaluación"), NAME)).toContainText("Planeación");
  });
});

test.describe("as a coordinator of another faculty", () => {
  test.use({ storageState: storageState("outsider") });

  test("does not see the process", async ({ page }) => {
    await page.goto("/quality");
    await expect(section(page, "Autoevaluación")).toBeVisible();
    await expect(row(section(page, "Autoevaluación"), NAME)).toHaveCount(0);
  });
});
