import { Button } from "@carbon/react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { mockApi } from "@/test/mockApi";

import { useApiData } from "./useApiData";

function Probe({ path, label }: { path: string | null; label: string }) {
  const { data, error, loading, reload } = useApiData<{ name: string }>(path, "fallback");
  return (
    <div>
      <p>{`${label}: ${loading ? "loading" : (error ?? data?.name ?? "none")}`}</p>
      <Button onClick={reload}>{`reload ${label}`}</Button>
    </div>
  );
}

describe("useApiData", () => {
  it("shares one request between screens that ask for the same path", async () => {
    const fetchMock = mockApi({ "GET /api/v1/thing/": () => ({ body: { name: "Thing" } }) });
    render(
      <>
        <Probe path="/api/v1/thing/" label="a" />
        <Probe path="/api/v1/thing/" label="b" />
      </>,
    );
    expect(await screen.findByText("a: Thing")).toBeVisible();
    expect(screen.getByText("b: Thing")).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("reloads on request and shows the backend's message on failure", async () => {
    let calls = 0;
    mockApi({
      "GET /api/v1/thing/": () => {
        calls += 1;
        return calls === 1
          ? { body: { name: "Thing" } }
          : { status: 403, body: { detail: "No access" } };
      },
    });
    render(<Probe path="/api/v1/thing/" label="a" />);
    expect(await screen.findByText("a: Thing")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "reload a" }));
    expect(await screen.findByText("a: No access")).toBeVisible();
    expect(calls).toBe(2);
  });

  it("makes no request without a path", async () => {
    const fetchMock = mockApi({});
    render(<Probe path={null} label="a" />);
    await waitFor(() => expect(screen.getByText("a: none")).toBeVisible());
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
