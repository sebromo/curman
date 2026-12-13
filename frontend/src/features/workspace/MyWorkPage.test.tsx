import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { mockApi } from "@/test/mockApi";

import MyWorkPage from "./MyWorkPage";

afterEach(() => {
  vi.unstubAllGlobals();
});

const item = {
  kind: "assessment",
  id: 3,
  title: "F1 Misión",
  detail: "Autoevaluación 2026",
  status: "draft",
  due_date: "2026-01-10",
  overdue: true,
  link: "/quality-work?process=1&tab=assessments",
};

describe("MyWorkPage", () => {
  it("lists overdue work with links and warns about unlinked accounts", async () => {
    mockApi({
      "GET /api/v1/workspace/my-work/": () => ({
        body: {
          linked_person: false,
          counts: {
            todo: 1,
            overdue: 1,
            awaiting_my_review: 0,
            upcoming: 0,
            unread_notifications: 2,
            open_evidence_requests_in_scope: 0,
          },
          todo: [item],
          awaiting_review: [],
          upcoming: [],
          overdue: [item],
        },
      }),
    });
    render(
      <MemoryRouter>
        <MyWorkPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/no está vinculada a una persona/)).toBeVisible();
    const links = screen.getAllByRole("link", { name: "F1 Misión" });
    expect(links[0]).toHaveAttribute("href", "/quality-work?process=1&tab=assessments");
    expect(screen.getAllByText("Valoración individual").length).toBeGreaterThan(0);
  });
});
