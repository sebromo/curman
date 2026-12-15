import { expect } from "@playwright/test";
import type { Locator, Page } from "@playwright/test";

/** A titled list section (ResourceList) or panel. */
export const section = (page: Page, title: string | RegExp): Locator =>
  page.getByRole("region", { name: title });

/** The row of a list section that contains `text`. */
export const row = (scope: Locator, text: string | RegExp): Locator =>
  scope.getByRole("row").filter({ hasText: text });

/** Opens the creation dialog of a list section and returns it. */
export async function openCreate(page: Page, title: string): Promise<Locator> {
  await section(page, title).getByRole("button", { name: "Crear", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: `Crear: ${title}` });
  await expect(dialog).toBeVisible();
  return dialog;
}

/** Saves a creation dialog and waits until it closes (the server accepted the record). */
export async function save(dialog: Locator): Promise<void> {
  await dialog.getByRole("button", { name: "Guardar" }).click();
  await expect(dialog).toBeHidden();
}

/**
 * Runs a row action. When the action asks for a value or a confirmation, fills `input` and
 * confirms in the dialog.
 */
export async function rowAction(
  page: Page,
  target: Locator,
  action: string,
  input?: { label: string | RegExp; value: string },
): Promise<void> {
  await target.getByRole("button", { name: action, exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Confirmar acción" });
  if (await dialog.isVisible()) {
    if (input) await dialog.getByLabel(input.label).fill(input.value);
    await dialog.getByRole("button", { name: action, exact: true }).click();
    await expect(dialog).toBeHidden();
  }
}

/**
 * Selects an option by its visible text, waiting for options loaded from the API. Works with a
 * Carbon `Select` and with a Carbon `ComboBox` (relation fields), whose label also names its
 * list of choices.
 */
export async function choose(field: Locator, text: string | RegExp): Promise<void> {
  const control = field.and(field.page().locator("select, input[role='combobox']"));
  if ((await control.evaluate((element) => element.tagName)) === "INPUT") {
    await expect(control).toBeEnabled();
    await control.click();
    await field.page().getByRole("option", { name: text }).first().click();
    return;
  }
  const option = control.locator("option").filter({ hasText: text }).first();
  await expect(option).toBeAttached();
  const value = await option.getAttribute("value");
  if (value === null) throw new Error(`Option without value: ${String(text)}`);
  await control.selectOption(value);
}
