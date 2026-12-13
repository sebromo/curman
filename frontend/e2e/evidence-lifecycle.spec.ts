import { expect, test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";

import { storageState, unique } from "./fixtures";
import type { UserKey } from "./fixtures";
import { choose, openCreate, row, save, section } from "./ui";

/**
 * Evidence lifecycle (scenario 5, browser part): a contributor registers evidence and uploads
 * versions, malformed files are refused, a different person verifies, the file is downloaded
 * through the authorized endpoint and other faculties never see it.
 */
test.describe.configure({ mode: "serial" });

const ITEM = `Acta del consejo de facultad ${unique()}`;
const PDF = Buffer.from("%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n");

async function evidenceAs(browser: Browser, user: UserKey): Promise<Page> {
  const context = await browser.newContext({ storageState: storageState(user) });
  const page = await context.newPage();
  await page.goto("/evidence");
  return page;
}

const versions = (page: Page) => section(page, "Versiones de archivos");

test("a contributor registers evidence and uploads checked file versions", async ({ browser }) => {
  const page = await evidenceAs(browser, "contributor");
  const dialog = await openCreate(page, "Evidencias");
  await dialog.getByLabel(/^Nombre/).fill(ITEM);
  await choose(dialog.getByLabel(/^Unidad responsable/), "Facultad de Ingeniería");
  await save(dialog);

  const item = row(section(page, "Evidencias"), ITEM);
  await expect(item).toBeVisible();
  const upload = item.getByLabel("Cargar versión");

  // The content must match the extension: a text file named .pdf is refused.
  await upload.setInputFiles({
    name: "acta.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("hola"),
  });
  await expect(page.getByRole("alert")).toContainText("no corresponde a su extensión");

  await upload.setInputFiles({ name: "acta.pdf", mimeType: "application/pdf", buffer: PDF });
  await expect(row(versions(page), ITEM)).toContainText("Sin verificar");
  await upload.setInputFiles({
    name: "acta-corregida.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.concat([PDF, Buffer.from("% corregida\n")]),
  });
  // Uploading again adds a version; the first one is kept.
  await expect(row(versions(page), "acta-corregida.pdf")).toContainText("2");
  await page.reload();
  await expect(row(section(page, "Evidencias"), ITEM)).toContainText("2");
  await expect(row(versions(page), "acta.pdf").first()).toBeVisible();

  // Whoever uploads cannot verify: the contributor has no verification decision.
  await row(versions(page), "acta-corregida.pdf").getByRole("button", { name: "Revisión" }).click();
  const review = section(page, /Revisión de acta-corregida.pdf v2/);
  await expect(review).toBeVisible();
  await expect(review.getByRole("button", { name: "Verificar" })).toHaveCount(0);
  await page.context().close();
});

test("another person verifies the new version and downloads it", async ({ browser }) => {
  const page = await evidenceAs(browser, "coordinator");
  const target = row(versions(page), "acta-corregida.pdf");
  await target.getByRole("button", { name: "Revisión" }).click();
  const review = section(page, /Revisión de acta-corregida.pdf v2/);
  await review.getByLabel("Observaciones").fill("Firmada por el decano; coincide con el original.");
  await review.getByRole("button", { name: "Verificar" }).click();
  await expect(review).toContainText("Firmada por el decano");
  await page.reload();
  await expect(row(versions(page), "acta-corregida.pdf")).toContainText("Verificada");
  await expect(row(versions(page), /acta\.pdf/).last()).toContainText("Sin verificar");

  const download = page.waitForEvent("download");
  await row(versions(page), "acta-corregida.pdf").getByRole("link", { name: "Descargar" }).click();
  const file = await download;
  expect(file.suggestedFilename()).toBe("acta-corregida.pdf");
  await page.context().close();
});

test("evidence of another faculty is neither listed nor downloadable", async ({ browser }) => {
  const owner = await evidenceAs(browser, "coordinator");
  const href = await row(versions(owner), "acta-corregida.pdf")
    .getByRole("link", { name: "Descargar" })
    .getAttribute("href");
  expect(href).toBeTruthy();
  await owner.context().close();

  const outsider = await evidenceAs(browser, "outsider");
  await expect(section(outsider, "Evidencias")).toBeVisible();
  await expect(row(section(outsider, "Evidencias"), ITEM)).toHaveCount(0);
  await expect(row(versions(outsider), "acta-corregida.pdf")).toHaveCount(0);
  // A direct request with the outsider's session is refused by the backend.
  const response = await outsider.request.get(href ?? "");
  expect([403, 404]).toContain(response.status());
  await outsider.context().close();
});
