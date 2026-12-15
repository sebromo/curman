import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

import { queryClient } from "@/shared/api/query";
import i18n, { DEFAULT_LANGUAGE } from "@/shared/i18n";

// Failures show at once in tests; a retry would only delay the error under test.
queryClient.setDefaultOptions({
  queries: { ...queryClient.getDefaultOptions().queries, retry: false },
});

beforeEach(async () => {
  localStorage.clear();
  await i18n.changeLanguage(DEFAULT_LANGUAGE);
});

afterEach(() => {
  cleanup();
  // Each test starts with an empty cache, as a fresh page load does.
  queryClient.clear();
});

// jsdom lacks ResizeObserver, which Carbon's modal and overflow components use to measure
// themselves. A no-op stub is enough: layout is not under test.
class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
if (!("ResizeObserver" in globalThis)) {
  Object.defineProperty(globalThis, "ResizeObserver", { value: ResizeObserverStub });
}

// jsdom does not lay out, so it lacks scrollIntoView, which Carbon's ComboBox calls to keep the
// highlighted choice in view.
Object.defineProperty(Element.prototype, "scrollIntoView", {
  value: () => undefined,
  configurable: true,
  writable: true,
});
