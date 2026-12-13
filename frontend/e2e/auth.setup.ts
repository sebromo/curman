import { test as setup } from "@playwright/test";

import { USERS, signIn, storageState } from "./fixtures";
import type { UserKey } from "./fixtures";

// One real login per account; specs reuse the resulting session cookies.
for (const key of Object.keys(USERS) as UserKey[]) {
  setup(`sign in as ${key}`, async ({ page }) => {
    await signIn(page, USERS[key]);
    await page.context().storageState({ path: storageState(key) });
  });
}
