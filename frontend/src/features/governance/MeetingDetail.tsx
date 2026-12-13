import {
  Button,
  NumberInput,
  Select,
  SelectItem,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
  TextArea,
  TextInput,
} from "@carbon/react";
import { useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { EmptyState, LoadingState, Notice, Section, StatusTag } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

type Meeting = components["schemas"]["Meeting"];
type AttendanceStatus = components["schemas"]["AttendanceStatusEnum"];

const BASE = "/api/v1/governance/meetings/";
const ATTENDANCE: AttendanceStatus[] = ["invited", "present", "absent", "excused"];

function text(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

export default function MeetingDetail({ id, onChanged }: { id: number; onChanged: () => void }) {
  const { t } = useTranslation("governance");
  const { can } = useAccess();
  const format = useFormatters();
  const { data, error, reload } = useApiData<Meeting>(`${BASE}${String(id)}/`, t("errors.load"));
  const [actionError, setActionError] = useState<string | null>(null);
  // Unsaved edits; the stored record is the default.
  const [attendanceEdits, setAttendanceEdits] = useState<Record<number, AttendanceStatus>>({});
  const [minutesDraft, setMinutesDraft] = useState<string | null>(null);

  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return <LoadingState />;
  const meeting = data;
  const editable = meeting.minutes_status !== "approved" && can("governance.change_meeting");
  const held = meeting.status === "held";
  const minutes = minutesDraft ?? meeting.minutes;
  const attendance: Record<number, AttendanceStatus> = {
    ...Object.fromEntries(meeting.attendance.map((a) => [a.person, a.status ?? "invited"])),
    ...attendanceEdits,
  };

  async function call(path: string, body: unknown) {
    setActionError(null);
    try {
      await apiRequest(`${BASE}${String(meeting.id)}/${path}/`, { method: "POST", body });
      setAttendanceEdits({});
      setMinutesDraft(null);
      reload();
      onChanged();
      return true;
    } catch (caught) {
      setActionError(caught instanceof ApiError ? caught.message : t("errors.action"));
      return false;
    }
  }

  async function submitForm(
    event: SubmitEvent<HTMLFormElement>,
    path: string,
    build: (form: FormData) => unknown,
  ) {
    event.preventDefault();
    const formElement = event.currentTarget;
    if (await call(path, build(new FormData(formElement)))) formElement.reset();
  }

  return (
    <Section title={t("detail.title", { title: meeting.title })} level={2}>
      <p>
        {meeting.committee_label} · {format.dateTime(meeting.scheduled_start)}
        {meeting.location && ` · ${meeting.location}`}{" "}
        <StatusTag status={meeting.status} label={t(`enums.meeting.${meeting.status}`)} />{" "}
        <StatusTag
          status={meeting.minutes_status === "none" ? "draft" : meeting.minutes_status}
          label={t(`enums.minutes.${meeting.minutes_status}`)}
        />
      </p>
      {meeting.cancellation_reason && (
        <Notice kind="info">
          {t("detail.cancelled", { reason: meeting.cancellation_reason })}
        </Notice>
      )}
      {actionError && <Notice kind="error">{actionError}</Notice>}

      <h3>{t("detail.agenda")}</h3>
      {meeting.agenda.length === 0 ? (
        <EmptyState title={t("detail.noAgenda")} />
      ) : (
        <ol>
          {meeting.agenda.map((item) => (
            <li key={item.id}>
              <strong>{item.title}</strong>
              {item.requirement_code && ` (${item.requirement_code})`}
              {item.description && <p>{item.description}</p>}
            </li>
          ))}
        </ol>
      )}
      {editable && (
        <form
          className="cm-inline-form"
          onSubmit={(event) =>
            void submitForm(event, "agenda", (form) => ({
              title: text(form, "title"),
              description: text(form, "description"),
              position: meeting.agenda.length + 1,
            }))
          }
        >
          <TextInput id="agenda-title" name="title" labelText={t("fields.agendaTitle")} required />
          <TextInput
            id="agenda-description"
            name="description"
            labelText={t("fields.description")}
          />
          <Button type="submit" size="md" kind="tertiary">
            {t("actions.addAgenda")}
          </Button>
        </form>
      )}

      <h3>{t("detail.attendance")}</h3>
      <TableContainer>
        <Table size="sm" aria-label={t("detail.attendance")}>
          <TableHead>
            <TableRow>
              <TableHeader>{t("fields.person")}</TableHeader>
              <TableHeader>{t("fields.attendance")}</TableHeader>
            </TableRow>
          </TableHead>
          <TableBody>
            {meeting.attendance.map((row) => (
              <TableRow key={row.id}>
                <TableCell>{row.person_label}</TableCell>
                <TableCell>
                  {editable ? (
                    <Select
                      id={`attendance-${String(row.person)}`}
                      labelText={t("fields.attendanceFor", { person: row.person_label })}
                      hideLabel
                      size="sm"
                      value={attendance[row.person] ?? "invited"}
                      onChange={(event) =>
                        setAttendanceEdits({
                          ...attendanceEdits,
                          [row.person]:
                            ATTENDANCE.find((v) => v === event.target.value) ?? "invited",
                        })
                      }
                    >
                      {ATTENDANCE.map((value) => (
                        <SelectItem
                          key={value}
                          value={value}
                          text={t(`enums.attendance.${value}`)}
                        />
                      ))}
                    </Select>
                  ) : (
                    t(`enums.attendance.${row.status ?? "invited"}`)
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      {editable && held && (
        <Button
          size="md"
          kind="tertiary"
          onClick={() =>
            void call(
              "attendance",
              Object.entries(attendance).map(([person, status]) => ({
                person: Number(person),
                status,
              })),
            )
          }
        >
          {t("actions.saveAttendance")}
        </Button>
      )}

      <h3>{t("detail.minutes")}</h3>
      {editable && held ? (
        <>
          <TextArea
            id="minutes"
            labelText={t("fields.minutes")}
            rows={8}
            value={minutes}
            onChange={(event) => setMinutesDraft(event.target.value)}
          />
          <div className="cm-row-actions">
            <Button size="md" kind="tertiary" onClick={() => void call("minutes", { minutes })}>
              {t("actions.saveMinutes")}
            </Button>
            {can("governance.approve_minutes") && meeting.minutes_status === "draft" && (
              <Button size="md" onClick={() => void call("approve-minutes", {})}>
                {t("actions.approveMinutes")}
              </Button>
            )}
          </div>
        </>
      ) : (
        <p className="cm-preformatted">{meeting.minutes || t("detail.noMinutes")}</p>
      )}
      {!held && meeting.status === "scheduled" && (
        <p className="cm-help">{t("detail.holdFirst")}</p>
      )}

      <h3>{t("detail.decisions")}</h3>
      {meeting.decisions.length === 0 ? (
        <EmptyState title={t("detail.noDecisions")} />
      ) : (
        <ul>
          {meeting.decisions.map((d) => (
            <li key={d.id}>
              <strong>{t(`enums.decision.${d.kind ?? "decision"}`)}:</strong> {d.text}
              {d.votes_for !== null &&
                d.votes_for !== undefined &&
                ` (${t("detail.votes", {
                  yes: d.votes_for,
                  no: d.votes_against ?? 0,
                  abstain: d.abstentions ?? 0,
                })})`}
              {d.target_ref && ` · ${d.target_ref}`}
            </li>
          ))}
        </ul>
      )}
      {editable && held && (
        <form
          className="cm-inline-form"
          onSubmit={(event) =>
            void submitForm(event, "decision", (form) => {
              const body: Record<string, unknown> = {
                kind: text(form, "kind"),
                text: text(form, "text"),
              };
              for (const key of ["votes_for", "votes_against", "abstentions"]) {
                const value = text(form, key);
                if (value !== "") body[key] = Number(value);
              }
              return body;
            })
          }
        >
          <Select
            id="decision-kind"
            name="kind"
            labelText={t("fields.kind")}
            defaultValue="decision"
          >
            {(["decision", "agreement", "recommendation"] as const).map((value) => (
              <SelectItem key={value} value={value} text={t(`enums.decision.${value}`)} />
            ))}
          </Select>
          <TextArea
            id="decision-text"
            name="text"
            labelText={t("fields.decision")}
            required
            rows={2}
          />
          <NumberInput
            id="votes-for"
            name="votes_for"
            label={t("fields.votesFor")}
            min={0}
            allowEmpty
          />
          <NumberInput
            id="votes-against"
            name="votes_against"
            label={t("fields.votesAgainst")}
            min={0}
            allowEmpty
          />
          <NumberInput
            id="abstentions"
            name="abstentions"
            label={t("fields.abstentions")}
            min={0}
            allowEmpty
          />
          <Button type="submit" size="md" kind="tertiary">
            {t("actions.addDecision")}
          </Button>
        </form>
      )}

      <h3>{t("detail.commitments")}</h3>
      {meeting.commitments.length === 0 ? (
        <EmptyState title={t("detail.noCommitments")} />
      ) : (
        <ul>
          {meeting.commitments.map((c) => (
            <li key={c.id}>
              {c.description} · {c.responsible_label} · {format.date(c.due_date)}{" "}
              <StatusTag status={c.status} label={t(`enums.commitment.${c.status}`)} />
            </li>
          ))}
        </ul>
      )}
      {editable && held && (
        <form
          className="cm-inline-form"
          onSubmit={(event) =>
            void submitForm(event, "commitment", (form) => ({
              description: text(form, "description"),
              responsible: Number(text(form, "responsible")),
              due_date: text(form, "due_date"),
            }))
          }
        >
          <TextArea
            id="commitment-description"
            name="description"
            labelText={t("fields.commitment")}
            required
            rows={2}
          />
          <Select
            id="commitment-responsible"
            name="responsible"
            labelText={t("fields.responsible")}
            required
            defaultValue=""
          >
            <SelectItem value="" text="" />
            {meeting.attendance.map((a) => (
              <SelectItem key={a.person} value={String(a.person)} text={a.person_label} />
            ))}
          </Select>
          <TextInput
            id="commitment-due"
            name="due_date"
            type="date"
            labelText={t("fields.dueDate")}
            required
          />
          <Button type="submit" size="md" kind="tertiary">
            {t("actions.addCommitment")}
          </Button>
        </form>
      )}
    </Section>
  );
}
