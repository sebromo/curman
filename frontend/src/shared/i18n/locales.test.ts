import { describe, expect, it } from "vitest";

import { resources } from "./index";

const PLURAL_SUFFIX = /_(zero|one|two|few|many|other)$/;

function flatten(node: unknown, prefix = ""): Map<string, string> {
  const entries = new Map<string, string>();
  if (typeof node === "string") {
    entries.set(prefix, node);
  } else if (typeof node === "object" && node !== null) {
    for (const [key, value] of Object.entries(node)) {
      for (const [path, text] of flatten(value, prefix ? `${prefix}.${key}` : key)) {
        entries.set(path, text);
      }
    }
  }
  return entries;
}

function baseKeys(entries: Map<string, string>): Set<string> {
  return new Set([...entries.keys()].map((key) => key.replace(PLURAL_SUFFIX, "")));
}

function placeholders(text: string): string[] {
  return [...text.matchAll(/{{\s*(\w+)\s*}}/g)].map((match) => match[1] ?? "").sort();
}

const namespaces = Object.keys(resources.es);

describe("translation resources", () => {
  it("provide the same namespaces in Spanish and English", () => {
    expect(Object.keys(resources.en).sort()).toEqual([...namespaces].sort());
  });

  describe.each(namespaces)("namespace %s", (namespace) => {
    const es = flatten(resources.es[namespace as keyof typeof resources.es]);
    const en = flatten(resources.en[namespace as keyof typeof resources.en]);

    it("has identical keys in both languages", () => {
      expect([...baseKeys(es)].sort()).toEqual([...baseKeys(en)].sort());
    });

    it("has no empty translations", () => {
      for (const [key, text] of [...es, ...en]) {
        expect(text.trim(), key).not.toBe("");
      }
    });

    it("uses the same interpolation placeholders in both languages", () => {
      for (const [key, text] of es) {
        const counterpart = en.get(key) ?? en.get(key.replace(PLURAL_SUFFIX, "_other"));
        if (counterpart !== undefined) {
          expect(placeholders(counterpart), key).toEqual(placeholders(text));
        }
      }
    });
  });
});
