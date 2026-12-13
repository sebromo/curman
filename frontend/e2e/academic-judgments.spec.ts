import { expect, test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";

import { SEEDED_PROCESS, storageState } from "./fixtures";
import type { UserKey } from "./fixtures";
import { choose, openCreate, row, rowAction, save, section } from "./ui";

/**
 * Scenarios 3 and 4: individual assessments, committee deliberation with dissent and consensus,
 * and a formal academic judgment that becomes immutable once approved.
 */
test.describe.configure({ mode: "serial" });

async function workspaceAs(browser: Browser, user: UserKey, tab?: string): Promise<Page> {
  const context = await browser.newContext({ storageState: storageState(user) });
  const page = await context.newPage();
  await page.goto("/quality-work");
  await choose(page.getByRole("combobox", { name: "Proceso", exact: true }), SEEDED_PROCESS);
  if (tab) await page.getByRole("tab", { name: tab }).click();
  return page;
}

test("evaluators record and submit independent, argued assessments", async ({ browser }) => {
  const ana = await workspaceAs(browser, "ana");

  // The argument is required: the dialog refuses to save without it.
  let dialog = await openCreate(ana, "Valoraciones individuales");
  await choose(dialog.getByLabel(/^Requisito/), "Proyecto educativo");
  await dialog.getByLabel("Valor", { exact: true }).fill("3");
  await dialog.getByRole("button", { name: "Guardar" }).click();
  await expect(dialog.getByText("Este campo es obligatorio.")).toBeVisible();
  await dialog
    .getByLabel(/^Argumento/)
    .fill("El PEI está actualizado, pero su apropiación es parcial.");
  await save(dialog);

  const assessments = section(ana, "Valoraciones individuales");
  const mine = row(assessments, "Evaluador, Ana");
  await expect(mine).toContainText("Borrador");
  await rowAction(ana, mine, "Enviar");
  await expect(mine).toContainText("Enviada");

  // A submitted assessment stays submitted after a reload (persisted, not local state).
  await ana.reload();
  await expect(row(section(ana, "Valoraciones individuales"), "Evaluador, Ana")).toContainText(
    "Enviada",
  );

  const beto = await workspaceAs(browser, "beto");
  dialog = await openCreate(beto, "Valoraciones individuales");
  await choose(dialog.getByLabel(/^Requisito/), "Proyecto educativo");
  await dialog.getByLabel("Valor", { exact: true }).fill("5");
  await dialog.getByLabel(/^Argumento/).fill("Hay evidencia amplia de apropiación del PEI.");
  await save(dialog);
  // Evaluators never see each other's assessments.
  const betoList = section(beto, "Valoraciones individuales");
  await expect(row(betoList, "Evaluador, Beto")).toBeVisible();
  await expect(row(betoList, "Evaluador, Ana")).toHaveCount(0);
  await rowAction(beto, row(betoList, "Evaluador, Beto"), "Enviar");

  await ana.context().close();
  await beto.context().close();
});

test("the committee deliberates, records dissent and closes with an agreement", async ({
  browser,
}) => {
  const coordinator = await workspaceAs(browser, "coordinator", "Deliberación");
  const dialog = await openCreate(coordinator, "Deliberaciones");
  await choose(dialog.getByLabel(/^Requisito/), "Proyecto educativo");
  await choose(dialog.getByLabel("Comité", { exact: true }), "Comité de autoevaluación");
  await save(dialog);
  await rowAction(coordinator, row(section(coordinator, "Deliberaciones"), "F1"), "Abrir");
  const panel = section(coordinator, /Deliberación: F1/);
  await expect(panel).toContainText("Abierta");

  // Committee members contribute; entries are append-only.
  const ana = await workspaceAs(browser, "ana", "Deliberación");
  await rowAction(ana, row(section(ana, "Deliberaciones"), "F1"), "Abrir");
  const anaPanel = section(ana, /Deliberación: F1/);
  await anaPanel.getByLabel("Tipo de intervención").selectOption({ label: "Propuesta" });
  await anaPanel
    .getByLabel("Intervención", { exact: true })
    .fill("Propongo nivel medio: la apropiación es parcial.");
  await anaPanel.getByLabel("Valor propuesto", { exact: true }).fill("3");
  await anaPanel.getByRole("button", { name: "Registrar intervención" }).click();
  await expect(anaPanel).toContainText("propone 3");
  // Only those allowed to close a deliberation see that form.
  await expect(anaPanel.getByRole("button", { name: "Cerrar deliberación" })).toHaveCount(0);

  const beto = await workspaceAs(browser, "beto", "Deliberación");
  await rowAction(beto, row(section(beto, "Deliberaciones"), "F1"), "Abrir");
  const betoPanel = section(beto, /Deliberación: F1/);
  await betoPanel.getByLabel("Tipo de intervención").selectOption({ label: "Disenso" });
  await betoPanel
    .getByLabel("Intervención", { exact: true })
    .fill("Considero que el nivel es alto.");
  await betoPanel.getByRole("button", { name: "Registrar intervención" }).click();
  await expect(betoPanel).toContainText("Considero que el nivel es alto.");

  await coordinator.reload();
  const closing = section(coordinator, /Deliberación: F1/);
  await expect(closing).toContainText("Considero que el nivel es alto.");
  await closing.getByLabel("Tipo de acuerdo").selectOption({ label: "Mayoría (con disenso)" });
  await closing.getByLabel("Conclusión", { exact: true }).fill("Nivel medio por mayoría.");
  await closing.getByLabel("Posiciones disidentes").fill("Beto: nivel alto.");
  await closing.getByRole("button", { name: "Cerrar deliberación" }).click();
  await expect(closing).toContainText("Cerrada");
  await expect(closing).toContainText("Beto: nivel alto.");
  await expect(closing.getByRole("button", { name: "Registrar intervención" })).toHaveCount(0);

  for (const page of [coordinator, ana, beto]) await page.context().close();
});

test("a formal judgment is justified, approved and then only corrected by a new version", async ({
  browser,
}) => {
  const coordinator = await workspaceAs(browser, "coordinator", "Juicios");
  const dialog = await openCreate(coordinator, "Juicios académicos");
  await choose(dialog.getByLabel(/^Requisito/), "Proyecto educativo");
  await choose(dialog.getByLabel("Deliberación", { exact: true }), "F1");
  await dialog.getByLabel("Valor", { exact: true }).fill("3");
  await dialog
    .getByLabel(/^Justificación académica/)
    .fill("Deliberación cerrada por mayoría: apropiación parcial del PEI.");
  await save(dialog);

  const judgments = section(coordinator, "Juicios académicos");
  const draft = row(judgments, "Borrador");
  await rowAction(coordinator, draft, "Enviar a revisión");
  const inReview = row(judgments, "En revisión");
  await rowAction(coordinator, inReview, "Aprobar");
  const approved = row(judgments, "Aprobado");
  await expect(approved).toBeVisible();
  await expect(approved.getByRole("button", { name: "Enviar a revisión" })).toHaveCount(0);

  // A correction needs a reason and creates a new draft version; the approved one is kept.
  await rowAction(coordinator, approved, "Registrar corrección", {
    label: /Motivo de la corrección/,
    value: "Se incorporó evidencia nueva del consejo académico.",
  });
  await coordinator.reload();
  await expect(row(section(coordinator, "Juicios académicos"), "Borrador")).toContainText("2");
  await expect(row(section(coordinator, "Juicios académicos"), "Aprobado")).toBeVisible();

  // Evaluators cannot approve judgments.
  const ana = await workspaceAs(browser, "ana", "Juicios");
  await expect(ana.getByRole("button", { name: "Aprobar" })).toHaveCount(0);

  await coordinator.context().close();
  await ana.context().close();
});
