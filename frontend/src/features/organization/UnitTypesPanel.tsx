import {
  Button,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TextInput,
} from "@carbon/react";
import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";

type UnitType = components["schemas"]["UnitType"];
type UnitTypePage = components["schemas"]["PaginatedUnitTypeList"];
const ENDPOINT = "/api/v1/organization/unit-types/";
const PAGE_SIZE = 25;

function formText(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim() : "";
}

export default function UnitTypesPanel({ onChanged }: { onChanged?: () => void }) {
  const { t } = useTranslation("organization");
  const { can } = useAccess();
  const [loaded, setLoaded] = useState<{
    key: string;
    page: UnitTypePage | null;
    error: string | null;
  } | null>(null);
  const [offset, setOffset] = useState(0);
  const [reloads, setReloads] = useState(0);
  const [actionError, setActionError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [editing, setEditing] = useState<UnitType | null>(null);
  const canCreate = can("organization.add_unittype");
  const canChange = can("organization.change_unittype");
  const canView = can("organization.view_unittype");
  const requestKey = `${offset}|${reloads}`;

  useEffect(() => {
    if (!canView) return;
    let cancelled = false;
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
    apiRequest<UnitTypePage>(`${ENDPOINT}?${params}`)
      .then((result) => {
        if (!cancelled) {
          setLoaded({ key: requestKey, page: result, error: null });
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setLoaded({
            key: requestKey,
            page: null,
            error: caught instanceof ApiError ? caught.message : t("errors.generic"),
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [canView, offset, reloads, requestKey, t]);

  async function save(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = {
      code: formText(form, "code"),
      name: formText(form, "name"),
      name_en: formText(form, "name_en"),
    };
    setFormError(null);
    try {
      if (editing) {
        await apiRequest(`${ENDPOINT}${String(editing.id)}/`, { method: "PATCH", body });
      } else {
        await apiRequest(ENDPOINT, { method: "POST", body });
      }
      setEditing(null);
      setShowCreate(false);
      setReloads((value) => value + 1);
      onChanged?.();
    } catch (caught) {
      setFormError(caught instanceof ApiError ? caught.message : t("errors.generic"));
    }
  }

  async function setActive(unitType: UnitType, is_active: boolean) {
    setActionError(null);
    try {
      await apiRequest(`${ENDPOINT}${String(unitType.id)}/`, {
        method: "PATCH",
        body: { is_active },
      });
      setReloads((value) => value + 1);
      onChanged?.();
    } catch (caught) {
      setActionError(caught instanceof ApiError ? caught.message : t("errors.generic"));
    }
  }

  if (!canView) return null;

  const showForm = showCreate || editing !== null;
  const current = loaded?.key === requestKey ? loaded : null;
  const page = current?.page ?? null;
  const error = actionError ?? current?.error ?? null;
  const loading = current === null;
  const rows = page?.results ?? [];

  return (
    <section className="cm-section" id="unit-types" aria-labelledby="unit-types-title">
      <div className="cm-section__header">
        <h2 id="unit-types-title">{t("sections.unitTypes")}</h2>
        {canCreate && (
          <Button
            kind="tertiary"
            size="sm"
            type="button"
            onClick={() => {
              setEditing(null);
              setShowCreate((value) => !value);
            }}
          >
            {t("actions.createUnitType")}
          </Button>
        )}
      </div>
      {showForm && (
        <form className="cm-form" onSubmit={(event) => void save(event)}>
          <TextInput
            id="unit-type-code"
            labelText={t("columns.code")}
            name="code"
            required
            defaultValue={editing?.code ?? ""}
          />
          <TextInput
            id="unit-type-name"
            labelText={t("columns.name")}
            name="name"
            required
            defaultValue={editing?.name ?? ""}
          />
          <TextInput
            id="unit-type-name-en"
            labelText={t("columns.nameEnglish")}
            name="name_en"
            defaultValue={editing?.name_en ?? ""}
          />
          {formError && (
            <p className="cm-error" role="alert">
              {formError}
            </p>
          )}
          <div className="cm-actions">
            <Button type="submit">{t("actions.saveUnitType")}</Button>
            <Button
              kind="tertiary"
              size="sm"
              type="button"
              onClick={() => {
                setEditing(null);
                setShowCreate(false);
                setFormError(null);
              }}
            >
              {t("actions.cancelUnitType")}
            </Button>
          </div>
        </form>
      )}
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
      {loading && <p role="status">{t("common:status.loading")}</p>}
      {!loading && !error && rows.length === 0 && (
        <p className="cm-muted">{t("unitTypes.empty")}</p>
      )}
      {!loading && !error && rows.length > 0 && (
        <>
          <div className="cm-table-scroll">
            <Table size="sm">
              <TableHead>
                <TableRow>
                  <TableHeader scope="col">{t("columns.code")}</TableHeader>
                  <TableHeader scope="col">{t("columns.name")}</TableHeader>
                  <TableHeader scope="col">{t("columns.nameEnglish")}</TableHeader>
                  <TableHeader scope="col">{t("columns.active")}</TableHeader>
                  {(canChange || canCreate) && (
                    <TableHeader scope="col">{t("common:table.actions")}</TableHeader>
                  )}
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((unitType) => (
                  <TableRow key={unitType.id}>
                    <TableCell>{unitType.code}</TableCell>
                    <TableCell>{unitType.name}</TableCell>
                    <TableCell>{unitType.name_en ?? ""}</TableCell>
                    <TableCell>
                      {unitType.is_active ? t("state.active") : t("state.inactive")}
                    </TableCell>
                    {(canChange || canCreate) && (
                      <TableCell>
                        {canChange && (
                          <>
                            <Button
                              kind="tertiary"
                              size="sm"
                              type="button"
                              onClick={() => {
                                setShowCreate(false);
                                setEditing(unitType);
                                setFormError(null);
                              }}
                            >
                              {t("actions.editUnitType")}
                            </Button>
                            <Button
                              kind="tertiary"
                              size="sm"
                              type="button"
                              onClick={() => void setActive(unitType, !unitType.is_active)}
                            >
                              {unitType.is_active ? t("actions.deactivate") : t("actions.activate")}
                            </Button>
                          </>
                        )}
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <nav className="cm-actions" aria-label={t("sections.unitTypes")}>
            <span>{t("common:table.count", { count: page?.count ?? 0 })}</span>
            <Button
              kind="tertiary"
              size="sm"
              type="button"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            >
              {t("common:table.previous")}
            </Button>
            <Button
              kind="tertiary"
              size="sm"
              type="button"
              disabled={offset + PAGE_SIZE >= (page?.count ?? 0)}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              {t("common:table.next")}
            </Button>
          </nav>
        </>
      )}
    </section>
  );
}
