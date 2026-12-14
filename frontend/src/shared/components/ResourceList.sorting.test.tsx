import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import ResourceList, { sortableFields } from "./ResourceList";

afterEach(() => {
  vi.unstubAllGlobals();
});

const UNITS = "/api/v1/organization/units/";
const rows = (...names: string[]) => ({
  body: { count: names.length, results: names.map((name, id) => ({ id, name, type: 1 })) },
});

function setup() {
  mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({ body: contextFor([], [moduleInfo("organization")]) }),
    [`GET ${UNITS}?limit=10&offset=0`]: () => rows("Beta", "Alpha"),
    [`GET ${UNITS}?limit=10&offset=0&ordering=name`]: () => rows("Alpha", "Beta"),
    [`GET ${UNITS}?limit=10&offset=0&ordering=-name`]: () => rows("Beta", "Alpha"),
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <ResourceList
            title="Unidades"
            endpoint={UNITS}
            columns={[
              { key: "name", label: "Nombre" },
              { key: "type", label: "Tipo" },
            ]}
          />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

const names = () =>
  screen
    .getAllByRole("row")
    .slice(1)
    .map((row) => within(row).getAllByRole("cell")[0]?.textContent);

describe("ResourceList sorting", () => {
  it("knows the sortable fields of an endpoint from the schema", () => {
    expect(sortableFields(`${UNITS}?parent=3`)).toContain("name");
    expect(sortableFields(UNITS)).not.toContain("type");
    expect(sortableFields("/api/v1/unknown/")).toEqual([]);
  });

  it("sorts on the server, cycling ascending, descending and off", async () => {
    setup();
    expect(await screen.findByText("Beta")).toBeVisible();
    // Only the column the API can sort gets a sort button.
    expect(screen.queryByRole("button", { name: /Tipo/ })).toBeNull();
    const header = screen.getByRole("button", { name: /Nombre/ });

    await userEvent.click(header);
    await screen.findByRole("columnheader", { name: /Nombre/ });
    expect(await screen.findAllByRole("row")).toHaveLength(3);
    await vi.waitFor(() => expect(names()).toEqual(["Alpha", "Beta"]));

    await userEvent.click(screen.getByRole("button", { name: /Nombre/ }));
    await vi.waitFor(() => expect(names()).toEqual(["Beta", "Alpha"]));
    expect(screen.getByRole("columnheader", { name: /Nombre/ })).toHaveAttribute(
      "aria-sort",
      "descending",
    );

    await userEvent.click(screen.getByRole("button", { name: /Nombre/ }));
    await vi.waitFor(() => expect(names()).toEqual(["Beta", "Alpha"]));
  });
});
