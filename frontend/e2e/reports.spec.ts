import { expect, test } from "@playwright/test";

import { storageState, unique } from "./fixtures";
import { choose, openCreate, row, save, section } from "./ui";

/**
 * Reports and dashboards: a report is created, gets ordered blocks, and prints only itself
 * (the browser's print gives the PDF).
 */
test.use({ storageState: storageState("coordinator") });

test("a report gets ordered blocks and prints only itself", async ({ page }) => {
  const title = `Informe de seguimiento ${unique()}`;
  await page.goto("/master-tables");

  const dialog = await openCreate(page, "Informes y tableros");
  await dialog.getByLabel(/^Título/).fill(title);
  await choose(dialog.getByLabel(/^Unidad/), "Facultad de Ingeniería");
  await save(dialog);

  const reports = section(page, "Informes y tableros");
  await row(reports, title).getByRole("button", { name: "Abrir" }).click();
  const report = section(page, title);
  await expect(report.getByText("Este informe aún no tiene bloques.")).toBeVisible();

  for (const text of ["Primer párrafo.", "Segundo párrafo."]) {
    await report.getByLabel("Texto", { exact: true }).fill(text);
    await report.getByRole("button", { name: "Agregar bloque" }).click();
    await expect(report.getByRole("article").filter({ hasText: text })).toBeVisible();
    await expect(report.getByLabel("Texto", { exact: true })).toHaveValue("");
  }
  await report.getByRole("button", { name: "Subir" }).nth(1).click();
  await expect(report.getByRole("article").first()).toContainText("Segundo párrafo.");

  // An issued copy keeps the report as it is now.
  await report.getByLabel("Nota de la copia").fill("Autoevaluación 2027");
  await report.getByRole("button", { name: "Emitir una copia" }).click();
  await expect(page.getByText(/Esta copia no cambia/)).toBeVisible();
  await expect(page.getByText(/Autoevaluación 2027/)).toBeVisible();
  await page.getByRole("button", { name: "Volver al informe vigente" }).click();
  await expect(report.getByRole("button", { name: "Agregar bloque" })).toBeVisible();

  await page.emulateMedia({ media: "print" });
  await expect(report.getByRole("article").filter({ hasText: "Primer párrafo." })).toBeVisible();
  await expect(report.getByRole("button", { name: "Agregar bloque" })).toBeHidden();
  await expect(reports).toBeHidden();
  await expect(page.getByRole("navigation").first()).toBeHidden();
});
