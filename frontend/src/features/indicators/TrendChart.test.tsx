import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import TrendChart from "./TrendChart";

describe("TrendChart", () => {
  it("labels reference lines, marks other versions and shows a hover tooltip", () => {
    const { container } = render(
      <TrendChart
        unit="%"
        points={[
          { period: "2024", value: 70, version: 1 },
          { period: "2025", value: 80, version: 2 },
        ]}
        references={[{ label: "Meta", value: 85 }]}
      />,
    );
    expect(screen.getByRole("img")).toBeVisible();
    expect(screen.getByText("Meta")).toBeInTheDocument();
    expect(container.querySelectorAll(".cm-trend__dot--other")).toHaveLength(1);
    const targets = container.querySelectorAll("rect");
    fireEvent.mouseEnter(targets[0] as Element);
    expect(screen.getByRole("status")).toHaveTextContent("2024");
    expect(screen.getByRole("status")).toHaveTextContent("versión 1");
  });
});
