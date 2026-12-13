import { useTranslation } from "react-i18next";

import { Notice } from "@/design-system";
import { apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";

type Version = components["schemas"]["SurveyVersion"];

const KINDS = ["single_choice", "multiple_choice", "scale", "number", "text", "date"] as const;

/** Questions of a draft version. Options are typed as "value=Label" lines (scale: numeric). */
export default function QuestionEditor({
  version,
  onChanged,
}: {
  version: Version;
  onChanged: () => void;
}) {
  const { t } = useTranslation("surveys");
  const draft = version.status === "draft";
  const problems = useApiData<string[]>(
    draft ? `/api/v1/surveys/versions/${String(version.id)}/problems/` : null,
    t("errors.load"),
  );

  return (
    <>
      {draft && problems.data && problems.data.length > 0 && (
        <Notice kind="warning" title={t("builder.problems")}>
          <ul>
            {problems.data.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </Notice>
      )}
      <ResourceList
        title={t("builder.questions")}
        description={draft ? t("builder.help") : t("builder.locked")}
        endpoint={`/api/v1/surveys/questions/?version=${String(version.id)}`}
        createPermission="surveys.add_question"
        fixedValues={{ version: version.id }}
        columns={[
          { key: "position", label: t("fields.position") },
          { key: "code", label: t("fields.code") },
          { key: "text", label: t("fields.question") },
          {
            key: "kind",
            label: t("fields.kind"),
            render: (row) => t(`enums.kind.${display(row.kind)}`),
          },
          { key: "required", label: t("fields.required") },
        ]}
        fields={
          draft
            ? [
                { name: "code", label: t("fields.code"), type: "text", required: true },
                { name: "position", label: t("fields.position"), type: "number" },
                { name: "text", label: t("fields.question"), type: "textarea", required: true },
                { name: "help_text", label: t("fields.hint"), type: "text" },
                {
                  name: "kind",
                  label: t("fields.kind"),
                  type: "select",
                  required: true,
                  options: KINDS.map((k) => ({ value: k, label: t(`enums.kind.${k}`) })),
                },
                { name: "required", label: t("fields.required"), type: "checkbox" },
                { name: "min_value", label: t("fields.min"), type: "number" },
                { name: "max_value", label: t("fields.max"), type: "number" },
              ]
            : undefined
        }
        rowActions={
          draft
            ? [
                {
                  label: t("actions.setOptions"),
                  visible: (row) =>
                    ["single_choice", "multiple_choice", "scale"].includes(display(row.kind)),
                  input: {
                    label: t("fields.options"),
                    type: "textarea",
                    required: true,
                    helperText: t("builder.optionsHelp"),
                  },
                  run: (row, raw) => {
                    const options = raw
                      .split("\n")
                      .map((line) => line.trim())
                      .filter(Boolean)
                      .map((line, position) => {
                        const [value = "", ...rest] = line.split("=");
                        const label = rest.join("=").trim() || value.trim();
                        const numeric = Number(value);
                        return {
                          value: value.trim(),
                          label,
                          position,
                          numeric_value:
                            row.kind === "scale" && !Number.isNaN(numeric) ? String(numeric) : null,
                        };
                      });
                    return apiRequest(`/api/v1/surveys/questions/${display(row.id)}/`, {
                      method: "PATCH",
                      body: { options },
                    }).finally(() => {
                      problems.reload();
                      onChanged();
                    });
                  },
                },
                {
                  label: t("actions.delete"),
                  danger: true,
                  confirm: () => t("confirm.deleteQuestion"),
                  run: (row) =>
                    apiRequest(`/api/v1/surveys/questions/${display(row.id)}/`, {
                      method: "DELETE",
                    }).finally(() => problems.reload()),
                },
              ]
            : undefined
        }
      />
    </>
  );
}
