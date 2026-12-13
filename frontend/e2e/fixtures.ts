import { expect } from "@playwright/test";
import type { Page } from "@playwright/test";

/** Password of every seeded account (backend/tests_e2e/browser_seed.py). Test-only. */
export const PASSWORD = process.env.E2E_PASSWORD ?? "E2e-only-password-1";

/** Seeded accounts and the role each one holds (system roles from seed_roles). */
export const USERS = {
  admin: "e2e-admin", // superuser, created by the operator in a real deployment
  coordinator: "e2e-coord", // quality_coordinator, Facultad de Ingeniería
  contributor: "e2e-contrib", // evidence_contributor, Facultad de Ingeniería
  outsider: "e2e-outsider", // quality_coordinator, Facultad de Medicina
  ana: "e2e-ana", // evaluator + committee_member, Facultad de Ingeniería
  beto: "e2e-beto", // evaluator + committee_member, Facultad de Ingeniería
} as const;
export type UserKey = keyof typeof USERS;

export const SEEDED_PROCESS = "Autoevaluación institucional E2E";

export const storageState = (user: UserKey) => `e2e/.auth/${user}.json`;

/** Signs in through the login form, as a person would. */
export async function signIn(page: Page, username: string, password = PASSWORD): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Ingresar" }).click();
  await expect(page).toHaveURL(/\/$/);
}

/** A unique suffix so records created by a spec never collide with another run's. */
export const unique = () => Date.now().toString(36);
