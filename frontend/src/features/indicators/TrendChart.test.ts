import { describe, expect, it } from "vitest";

import { toTrendData } from "./TrendChart";

describe("toTrendData", () => {
  it("puts each definition version in its own series", () => {
    const data = toTrendData(
      [
        { period: "2024", value: 70, version: 1 },
        { period: "2025", value: 80, version: 2 },
        { period: "2026", value: 82, version: 2 },
      ],
      (version) => `v${String(version)}`,
    );
    expect(data).toEqual([
      { group: "v1", key: "2024", value: 70 },
      { group: "v2", key: "2025", value: 80 },
      { group: "v2", key: "2026", value: 82 },
    ]);
  });
});
