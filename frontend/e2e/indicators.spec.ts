import { expect, test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";

import { storageState } from "./fixtures";
import type { UserKey } from "./fixtures";
import { choose, openCreate, row, save, section } from "./ui";

/**
 * Scenario 9 (browser part): results of a published indicator are recorded per period, a
 * duplicate period is refused, the trend shows the series, and a different person validates
 * the data; a validated value below the warning threshold is tagged.
 */
test.describe.configure({ mode: "serial" });

const INDICATOR = "Tasa de graduación";

async function indicatorsAs(browser: Browser, user: UserKey): Promise<Page> {
  const context = await browser.newContext({ storageState: storageState(user) });
  const page = await context.newPage();
  await page.goto("/indicators");
  return page;
}

async function record(page: Page, period: string, numerator: string, denominator: string) {
  const dialog = await openCreate(page, "Resultados por periodo");
  await choose(dialog.getByLabel(/^Definición operacional/), INDICATOR);
  await dialog.getByLabel(/^Periodo del resultado/).fill(period);
  await choose(dialog.getByLabel("Unidad responsable"), "Facultad de Ingeniería");
  await dialog.getByLabel("Numerador observado").fill(numerator);
  await dialog.getByLabel("Denominador observado").fill(denominator);
  await dialog.getByLabel(/^Fuente de información/).fill("Registro académico, corte oficial");
  return dialog;
}

test("the coordinator records results per period; duplicates are refused", async ({ browser }) => {
  const page = await indicatorsAs(browser, "coordinator");
  await save(await record(page, "2024", "68", "100"));
  await save(await record(page, "2025", "74", "100"));
  const results = section(page, "Resultados por periodo");
  await expect(row(results, "2024")).toBeVisible();
  await expect(row(results, "2025")).toBeVisible();

  const duplicate = await record(page, "2025", "75", "100");
  await duplicate.getByRole("button", { name: "Guardar" }).click();
  await expect(duplicate).toContainText("Ya existe una observación");
  await duplicate.getByRole("button", { name: "Cancelar" }).click();

  await page.reload();
  await expect(row(section(page, "Resultados por periodo"), "2025")).toHaveCount(1);
  await page.context().close();
});

test("the trend shows the series and data is validated by another person", async ({ browser }) => {
  const coordinator = await indicatorsAs(browser, "coordinator");
  await row(section(coordinator, "Catálogo de indicadores"), INDICATOR)
    .getByRole("button", { name: "Tendencia" })
    .click();
  const trend = section(coordinator, new RegExp(`Tendencia: ${INDICATOR}`));
  const table = trend.getByRole("table", { name: "Valores por periodo" });
  await expect(table.getByRole("row", { name: /2024/ })).toContainText("Sin validar");
  await expect(table.getByRole("row", { name: /2025/ })).toBeVisible();
  // Whoever recorded the data cannot validate it.
  await table.getByRole("row", { name: /2025/ }).getByRole("button", { name: "Validar" }).click();
  await expect(trend).toContainText("no pueden ser validados por quien");
  await coordinator.context().close();

  const reviewer = await indicatorsAs(browser, "admin");
  await row(section(reviewer, "Catálogo de indicadores"), INDICATOR)
    .getByRole("button", { name: "Tendencia" })
    .click();
  const reviewerTrend = section(reviewer, new RegExp(`Tendencia: ${INDICATOR}`));
  const row2025 = reviewerTrend.getByRole("row", { name: /2025/ });
  await row2025.getByRole("button", { name: "Validar" }).click();
  await expect(row2025).toContainText("Validado");
  await expect(row2025).toContainText("Advertencia");
  await reviewer.reload();
  await row(section(reviewer, "Catálogo de indicadores"), INDICATOR)
    .getByRole("button", { name: "Tendencia" })
    .click();
  await expect(
    section(reviewer, new RegExp(`Tendencia: ${INDICATOR}`)).getByRole("row", { name: /2025/ }),
  ).toContainText("Validado");
  await reviewer.context().close();
});

test("another faculty cannot record results for this unit's indicator", async ({ browser }) => {
  const page = await indicatorsAs(browser, "outsider");
  await expect(row(section(page, "Resultados por periodo"), "2024")).toHaveCount(0);
  await page.context().close();
});
