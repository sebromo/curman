import { expect, test } from "@playwright/test";

import { storageState, unique } from "./fixtures";
import { openCreate, row, save, section } from "./ui";

/**
 * Institutional configuration: the foundational sections live in one place, in the order they
 * build on each other, and a missing related record is created from the form that needs it
 * without losing what was already typed.
 */
test.describe.configure({ mode: "serial" });
test.use({ storageState: storageState("admin") });

const id = unique();
const UNIT_CODE = `E2E-U-${id}`.toUpperCase();
const UNIT_NAME = `Centro de innovación ${id}`;
const TYPE_CODE = `centro-${id}`;
const TYPE_NAME = `Centro ${id}`;

test("the institution hub lists the foundational sections in order", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Configuración", exact: true }).click();
  await expect(page).toHaveURL(/\/institution$/);
  const sections = page.getByRole("navigation", {
    name: "Secciones de la configuración institucional",
  });
  await expect(sections.getByRole("link")).toHaveText([
    "Resumen",
    /Perfil institucional/,
    /Tipos de unidad/,
    /Estructura organizacional/,
    /Periodos académicos/,
    /Personas y cargos/,
    /Comités/,
  ]);
  await sections.getByRole("link", { name: /Estructura organizacional/ }).click();
  await expect(page).toHaveURL(/\/institution\/structure$/);
  await expect(section(page, "Unidades organizacionales")).toBeVisible();
});

test("the old organization address leads to the hub", async ({ page }) => {
  await page.goto("/organization");
  await expect(page).toHaveURL(/\/institution$/);
});

test("a unit type is created from the unit form, which keeps its values", async ({ page }) => {
  await page.goto("/institution/structure");
  const dialog = await openCreate(page, "Unidades organizacionales");
  await dialog.getByLabel(/^Código/).fill(UNIT_CODE);
  await dialog.getByLabel(/^Nombre/).fill(UNIT_NAME);

  await dialog.getByRole("button", { name: "Nuevo registro: Tipo de unidad" }).click();
  const nested = page.getByRole("dialog", { name: "Crear: Tipo de unidad" });
  await expect(nested).toBeVisible();
  // The header says where the user returns; the unit form waits, hidden, underneath.
  await expect(nested).toContainText("Crear: Unidades organizacionales");
  const typeForm = nested.locator("form:visible");
  await typeForm.getByLabel(/^Código/).fill(TYPE_CODE);
  await typeForm.getByLabel(/^Nombre/).fill(TYPE_NAME);
  await save(nested);

  // Back on the unit form: the new type is selected and the typed values are intact.
  const form = page.getByRole("dialog", { name: "Crear: Unidades organizacionales" });
  await expect(form.getByRole("status")).toHaveText(
    "Tipo de unidad: registro creado y seleccionado.",
  );
  await expect(form.getByLabel(/^Tipo de unidad/)).toHaveValue(/\d+/);
  await expect(form.getByLabel(/^Tipo de unidad/).locator("option:checked")).toHaveText(TYPE_NAME);
  await expect(form.getByLabel(/^Código/)).toHaveValue(UNIT_CODE);
  await expect(form.getByLabel(/^Nombre/)).toHaveValue(UNIT_NAME);
  await save(form);

  await expect(row(section(page, "Unidades organizacionales"), UNIT_CODE)).toBeVisible();
});
