import { expect, test } from "@playwright/test";

import { SEEDED_PROCESS, storageState, unique } from "./fixtures";
import { choose, openCreate, row, rowAction, save, section } from "./ui";

/**
 * Scenario 7 (browser part): a weakness found during self-evaluation becomes an improvement
 * plan; the plan cannot start without actions; progress is recorded, and execution is verified
 * only with evidence.
 */
test.describe.configure({ mode: "serial" });
test.use({ storageState: storageState("coordinator") });

const WEAKNESS = `Baja participación de egresados ${unique()}`;
const PLAN = `Plan de mejoramiento ${unique()}`;
const MANUAL_PLAN = `Plan sin acciones ${unique()}`;

test("a weakness of the process becomes an improvement plan", async ({ page }) => {
  await page.goto("/quality");
  await row(section(page, "Autoevaluación"), SEEDED_PROCESS)
    .getByRole("button", { name: "Abrir" })
    .click();

  const dialog = await openCreate(page, "Hallazgos");
  await dialog.getByLabel(/^Tipo/).selectOption("weakness");
  await dialog.getByLabel(/^Descripción/).fill(WEAKNESS);
  await save(dialog);
  await expect(row(section(page, "Hallazgos"), WEAKNESS)).toBeVisible();

  const form = page.getByRole("form", { name: "Crear plan de mejoramiento" });
  await expect(form.getByRole("button", { name: "Crear plan" })).toBeDisabled();
  // Carbon draws the checkbox on its label, which receives the click.
  await form.getByText(WEAKNESS).click();
  await expect(form.getByRole("checkbox", { name: WEAKNESS })).toBeChecked();
  await form.getByLabel("Título del plan").fill(PLAN);
  await form.getByLabel("Inicio", { exact: true }).fill("2026-03-01");
  await form.getByLabel("Fin", { exact: true }).fill("2027-02-28");
  await form.getByRole("button", { name: "Crear plan" }).click();
  // The finding now points at its plan and is no longer offered for another one.
  await expect(row(section(page, "Hallazgos"), WEAKNESS)).toContainText("#");
});

test("a plan without actions cannot start", async ({ page }) => {
  await page.goto("/improvement-plans");
  const dialog = await openCreate(page, "Planes");
  await dialog.getByLabel(/^Título/).fill(MANUAL_PLAN);
  await dialog.getByLabel(/^Origen/).selectOption("other");
  await choose(dialog.getByLabel(/^Unidad responsable/), "Facultad de Ingeniería");
  await dialog.getByLabel(/^Fecha inicial/).fill("2026-03-01");
  await dialog.getByLabel(/^Fecha final/).fill("2026-12-31");
  await save(dialog);

  const plans = section(page, "Planes");
  const plan = row(plans, MANUAL_PLAN);
  await expect(plan).toContainText("Borrador");
  await rowAction(page, plan, "Activar");
  await expect(plans).toContainText("Un plan requiere al menos una acción.");
  await expect(plan).toContainText("Borrador");
});

test("the plan from the finding runs its action; verification needs evidence", async ({ page }) => {
  await page.goto("/improvement-plans");
  const plans = section(page, "Planes");
  const plan = row(plans, PLAN);
  await expect(plan).toContainText("Autoevaluación");
  await expect(plan).toContainText("Borrador");

  // One action per finding, carrying the finding's description.
  const actions = section(page, "Acciones");
  const action = row(actions, WEAKNESS);
  await expect(action).toContainText("Pendiente");

  await rowAction(page, plan, "Activar");
  await expect(plan).toContainText("Activo");

  await action.getByLabel("Avance (%)").fill("100");
  await action.getByRole("button", { name: "Actualizar" }).click();
  await expect(action).toContainText("Ejecutada, por verificar");

  await rowAction(page, action, "Verificar");
  await expect(actions).toContainText(
    "Vincule al menos una versión de evidencia antes de verificar.",
  );
  await page.reload();
  await expect(row(section(page, "Acciones"), WEAKNESS)).toContainText("Ejecutada, por verificar");
});

test.describe("from another faculty", () => {
  test.use({ storageState: storageState("outsider") });

  test("the plan is not visible", async ({ page }) => {
    await page.goto("/improvement-plans");
    await expect(section(page, "Planes")).toBeVisible();
    await expect(row(section(page, "Planes"), PLAN)).toHaveCount(0);
  });
});
