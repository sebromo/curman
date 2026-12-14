import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/shared/i18n";
import { mockApi } from "@/test/mockApi";

import ImportPanel from "./ImportPanel";

afterEach(() => {
  vi.unstubAllGlobals();
});

const BASE = "/api/v1/master-tables/tables/9/import/";
const columns = [
  { id: 1, definition: 1, code: "doc", label: "Documento", data_type: "text" as const },
  { id: 2, definition: 1, code: "horas", label: "Horas", data_type: "integer" as const },
];

function preview(mapping: Record<string, string | null>, problems = 0) {
  return {
    body: {
      format: "csv",
      headers: ["ID", "Horas", "Extra"],
      mapping,
      unmapped_headers: ["Extra"],
      total_rows: 2,
      sample: [
        { doc: mapping.doc ? "7" : null, horas: 40 },
        { doc: mapping.doc ? "8" : null, horas: 20 },
      ],
      problem_count: problems,
      problems: problems ? [{ row: 1, messages: { doc: "Obligatorio." } }] : [],
    },
  };
}

const formOf = (init: RequestInit) => {
  expect(init.body).toBeInstanceOf(FormData);
  return init.body instanceof FormData ? init.body : new FormData();
};

describe("master table ImportPanel", () => {
  it("previews with the suggested mapping, lets the user remap, then imports", async () => {
    await i18n.changeLanguage("es");
    const sent: FormData[] = [];
    const onImported = vi.fn();
    mockApi({
      [`POST ${BASE}preview/`]: (init) => {
        const form = formOf(init);
        sent.push(form);
        return form.get("mapping")
          ? preview({ doc: "ID", horas: "Horas" })
          : preview({ doc: null, horas: "Horas" }, 1);
      },
      [`POST ${BASE}`]: (init) => {
        sent.push(formOf(init));
        return { body: { rows: 2, completeness: 100, problems: [] } };
      },
    });
    render(<ImportPanel snapshotId={9} columns={columns} onImported={onImported} />);

    const file = new File(["ID,Horas,Extra\n7,40,x\n8,20,y\n"], "docentes.csv", {
      type: "text/csv",
    });
    const input = document.querySelector<HTMLInputElement>('input[type="file"]');
    expect(input).not.toBeNull();
    if (input) await userEvent.upload(input, file);

    expect(await screen.findByText(/2 filas leídas del archivo CSV/)).toBeVisible();
    expect(screen.getByText(/1 fila tiene problemas/)).toBeVisible();
    expect(screen.getByText(/Columnas del archivo que no se importan: Extra/)).toBeVisible();
    expect(sent[0]?.get("mapping")).toBeNull();

    await userEvent.selectOptions(screen.getByLabelText("Documento"), "ID");
    expect(await screen.findByRole("cell", { name: "7" })).toBeVisible();
    const mapping = sent[1]?.get("mapping");
    expect(typeof mapping === "string" && JSON.parse(mapping)).toEqual({
      doc: "ID",
      horas: "Horas",
    });

    await userEvent.click(screen.getByLabelText("Conservarlas y agregar las del archivo"));
    await userEvent.click(screen.getByRole("button", { name: "Importar 2 filas" }));

    await vi.waitFor(() =>
      expect(onImported).toHaveBeenCalledWith(expect.objectContaining({ rows: 2 })),
    );
    expect(sent[2]?.get("mode")).toBe("append");
    expect(sent[2]?.get("file")).toBeInstanceOf(File);
  });

  it("shows the server's reason when a file cannot be read", async () => {
    await i18n.changeLanguage("es");
    mockApi({
      [`POST ${BASE}preview/`]: () => ({
        status: 400,
        body: ["Use un archivo CSV, TXT, JSON o XLSX."],
      }),
    });
    render(<ImportPanel snapshotId={9} columns={columns} onImported={vi.fn()} />);
    const input = document.querySelector<HTMLInputElement>('input[type="file"]');
    if (input) await userEvent.upload(input, new File(["x"], "a.csv"));
    expect(await screen.findByText("Use un archivo CSV, TXT, JSON o XLSX.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Importar/ })).toBeNull();
  });
});
