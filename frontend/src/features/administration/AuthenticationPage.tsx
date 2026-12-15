import {
  Button,
  Checkbox,
  CodeSnippet,
  Modal,
  PasswordInput,
  Select,
  SelectItem,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TextInput,
} from "@carbon/react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import {
  ConfirmDialog,
  EmptyState,
  LoadingState,
  Notice,
  PageHeader,
  Section,
  StatusTag,
} from "@/design-system";
import { ApiError } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { api, unwrap } from "@/shared/api/typed";
import { useFormatters } from "@/shared/i18n/format";

type Provider = components["schemas"]["AuthProvider"];
type Status = components["schemas"]["AuthConfigStatus"];
type CheckResult = components["schemas"]["AuthCheckResult"];
type ProviderCheck = components["schemas"]["AuthProviderCheck"];
type ProviderChange = components["schemas"]["AuthProviderChange"];
type ProviderInput = components["schemas"]["AuthProviderInputRequest"];
type TokenAuthMethod = components["schemas"]["TokenAuthMethodEnum"];

const TOKEN_METHODS: TokenAuthMethod[] = ["client_secret_basic", "client_secret_post"];
const isTokenMethod = (value: string): value is TokenAuthMethod =>
  TOKEN_METHODS.some((m) => m === value);

const errorText = (caught: unknown, fallback: string) =>
  caught instanceof ApiError ? caught.message : fallback;

/**
 * Administration › Authentication: the operator (a superuser) registers and maintains the
 * OpenID Connect providers people sign in with. Secrets are write-only; every change needs a
 * recent password confirmation and is recorded in the audit trail. The backend enforces all of
 * it; password sign-in always remains available.
 */
export default function AuthenticationPage() {
  const { t } = useTranslation("administration");
  const format = useFormatters();
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState<Status | null>(null);
  const [providers, setProviders] = useState<Provider[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(() => params.get("test_provider"));
  const [editing, setEditing] = useState<Provider | "new" | null>(null);
  const [pending, setPending] = useState<(() => Promise<void>) | null>(null);
  const [asking, setAsking] = useState(false);

  const [tick, setTick] = useState(0);
  const load = useCallback(() => {
    setTick((n) => n + 1);
    return Promise.resolve();
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      unwrap(api.GET("/api/v1/auth-config/")),
      unwrap(api.GET("/api/v1/auth-config/providers/")),
    ])
      .then(([loadedStatus, loadedProviders]) => {
        if (cancelled) return;
        setStatus(loadedStatus);
        setProviders(loadedProviders);
      })
      .catch((caught: unknown) => {
        if (!cancelled) setError(errorText(caught, t("loadFailed")));
      });
    return () => {
      cancelled = true;
    };
  }, [tick, t]);

  const testedProvider = params.get("test_provider");
  const testResult = params.get("test_result");

  /** Runs a change, asking for the password first when the confirmation has expired. */
  function guarded(action: () => Promise<void>) {
    setError(null);
    const until = status?.confirmed_until ? new Date(status.confirmed_until).getTime() : 0;
    if (until > Date.now()) {
      void action().catch((caught: unknown) => {
        setError(errorText(caught, t("loadFailed")));
      });
      return;
    }
    setPending(() => action);
    setAsking(true);
  }

  async function confirmPassword(password: string) {
    const updated = await unwrap(api.POST("/api/v1/auth-config/confirm/", { body: { password } }));
    setStatus(updated);
    setAsking(false);
    const action = pending;
    setPending(null);
    if (action) {
      await action().catch((caught: unknown) => {
        setError(errorText(caught, t("loadFailed")));
      });
    }
  }

  const current = providers?.find((p) => p.code === selected) ?? null;

  return (
    <>
      <PageHeader
        title={t("auth.title")}
        description={t("auth.description")}
        breadcrumbs={[{ label: t("title"), to: "/administration" }, { label: t("auth.title") }]}
        actions={
          <Button
            size="md"
            onClick={() => {
              guarded(() => {
                setEditing("new");
                return Promise.resolve();
              });
            }}
          >
            {t("auth.add")}
          </Button>
        }
        context={
          status
            ? [
                {
                  label: t("auth.changes"),
                  value: status.confirmed_until
                    ? t("auth.unlockedUntil", {
                        time: format.dateTime(status.confirmed_until),
                      })
                    : t("auth.locked"),
                },
              ]
            : undefined
        }
      />
      <Notice kind="info">{t("auth.breakGlass")}</Notice>
      {status && !status.secrets_key_configured && (
        <Notice kind="warning">{t("auth.noSecretsKey")}</Notice>
      )}
      {testedProvider && testResult && (
        <Notice
          kind={testResult === "ok" ? "success" : "error"}
          onClose={() => {
            params.delete("test_provider");
            params.delete("test_result");
            setParams(params, { replace: true });
          }}
        >
          {testResult === "ok"
            ? t("auth.signInTest.ok", { provider: testedProvider })
            : t("auth.signInTest.failed", { provider: testedProvider, reason: testResult })}
        </Notice>
      )}
      {error && <Notice onClose={() => setError(null)}>{error}</Notice>}
      {!providers && !error && <LoadingState />}
      {providers && (
        <ProviderTable
          providers={providers}
          selected={selected}
          onSelect={(code) => setSelected(code === selected ? null : code)}
        />
      )}
      {current && (
        <ProviderDetail
          key={current.code}
          provider={current}
          onChanged={load}
          guarded={guarded}
          onEdit={() => {
            guarded(() => {
              setEditing(current);
              return Promise.resolve();
            });
          }}
          onDeleted={() => {
            setSelected(null);
            void load();
          }}
        />
      )}
      {editing && (
        <ProviderForm
          provider={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(code) => {
            setEditing(null);
            setSelected(code);
            void load();
          }}
        />
      )}
      {asking && (
        <ConfirmPasswordDialog
          onConfirm={confirmPassword}
          onCancel={() => {
            setAsking(false);
            setPending(null);
          }}
        />
      )}
    </>
  );
}

function ProviderStatusTag({ provider }: { provider: Provider }) {
  const { t } = useTranslation("administration");
  if (provider.enabled) {
    return <StatusTag status="active" tone="success" label={t("state.enabled")} />;
  }
  return <StatusTag status="inactive" tone="neutral" label={t("state.disabled")} />;
}

function ProviderTable({
  providers,
  selected,
  onSelect,
}: {
  providers: Provider[];
  selected: string | null;
  onSelect: (code: string) => void;
}) {
  const { t } = useTranslation("administration");
  const format = useFormatters();
  return (
    <Section title={t("auth.providers")}>
      {providers.length === 0 ? (
        <EmptyState title={t("auth.empty")}>{t("auth.emptyHelp")}</EmptyState>
      ) : (
        <Table size="sm">
          <TableHead>
            <TableRow>
              <TableHeader scope="col">{t("columns.name")}</TableHeader>
              <TableHeader scope="col">{t("columns.code")}</TableHeader>
              <TableHeader scope="col">{t("auth.fields.issuer")}</TableHeader>
              <TableHeader scope="col">{t("columns.state")}</TableHeader>
              <TableHeader scope="col">{t("auth.lastValidation")}</TableHeader>
              <TableHeader scope="col">{t("auth.linked")}</TableHeader>
              <TableHeader scope="col">{t("columns.actions")}</TableHeader>
            </TableRow>
          </TableHead>
          <TableBody>
            {providers.map((p) => (
              <TableRow key={p.code}>
                <TableCell>
                  {p.name}
                  {p.configured_in === "environment" && (
                    <>
                      {" "}
                      <StatusTag status="info" tone="info" label={t("auth.fromEnvironment")} />
                    </>
                  )}
                </TableCell>
                <TableCell>{p.code}</TableCell>
                <TableCell>{p.issuer}</TableCell>
                <TableCell>
                  <ProviderStatusTag provider={p} />
                </TableCell>
                <TableCell>
                  {p.validated_at ? format.dateTime(p.validated_at) : t("auth.never")}
                </TableCell>
                <TableCell>{format.number(p.linked_identities)}</TableCell>
                <TableCell>
                  <Button
                    kind="tertiary"
                    size="sm"
                    aria-expanded={selected === p.code}
                    onClick={() => onSelect(p.code)}
                  >
                    {selected === p.code ? t("auth.close") : t("auth.manage")}
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </Section>
  );
}

function CheckList({ results }: { results: CheckResult[] }) {
  const { t } = useTranslation("administration");
  return (
    <Table size="sm">
      <TableHead>
        <TableRow>
          <TableHeader scope="col">{t("auth.check")}</TableHeader>
          <TableHeader scope="col">{t("auth.outcome")}</TableHeader>
          <TableHeader scope="col">{t("auth.detail")}</TableHeader>
        </TableRow>
      </TableHead>
      <TableBody>
        {results.map((r) => (
          <TableRow key={r.check}>
            <TableCell>{t(`auth.checks.${r.check}`, { defaultValue: r.check })}</TableCell>
            <TableCell>
              <StatusTag
                status={r.outcome}
                tone={r.outcome === "ok" ? "success" : r.outcome === "warn" ? "warning" : "danger"}
                label={t(`auth.outcomes.${r.outcome}`)}
              />
            </TableCell>
            <TableCell>{r.detail || "—"}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function ProviderDetail({
  provider,
  onChanged,
  guarded,
  onEdit,
  onDeleted,
}: {
  provider: Provider;
  onChanged: () => Promise<void>;
  guarded: (action: () => Promise<void>) => void;
  onEdit: () => void;
  onDeleted: () => void;
}) {
  const { t } = useTranslation("administration");
  const format = useFormatters();
  const code = provider.code;
  const stored = provider.configured_in === "database";
  const [checks, setChecks] = useState<ProviderCheck[] | null>(null);
  const [history, setHistory] = useState<ProviderChange[] | null>(null);
  const [latest, setLatest] = useState<CheckResult[] | null>(null);
  const [testing, setTesting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<"disable" | "delete" | null>(null);

  const [tick, setTick] = useState(0);
  const loadRecords = useCallback(() => {
    setTick((n) => n + 1);
    return Promise.resolve();
  }, []);

  useEffect(() => {
    let cancelled = false;
    const path = { params: { path: { code } } };
    Promise.all([
      unwrap(api.GET("/api/v1/auth-config/providers/{code}/checks/", path)),
      unwrap(api.GET("/api/v1/auth-config/providers/{code}/history/", path)),
    ])
      .then(([loadedChecks, loadedHistory]) => {
        if (cancelled) return;
        setChecks(loadedChecks);
        setHistory(loadedHistory);
      })
      .catch((caught: unknown) => {
        if (!cancelled) setMessage(errorText(caught, t("loadFailed")));
      });
    return () => {
      cancelled = true;
    };
  }, [code, tick, t]);

  async function runTest() {
    setTesting(true);
    setMessage(null);
    try {
      const result = await unwrap(
        api.POST("/api/v1/auth-config/providers/{code}/test/", { params: { path: { code } } }),
      );
      setLatest(result.results);
      await Promise.all([onChanged(), loadRecords()]);
    } catch (caught) {
      setMessage(errorText(caught, t("loadFailed")));
    } finally {
      setTesting(false);
    }
  }

  const path = { params: { path: { code } } };
  const enable = () =>
    guarded(async () => {
      await unwrap(api.POST("/api/v1/auth-config/providers/{code}/enable/", path));
      await Promise.all([onChanged(), loadRecords()]);
    });
  const disable = () =>
    guarded(async () => {
      await unwrap(api.POST("/api/v1/auth-config/providers/{code}/disable/", path));
      await Promise.all([onChanged(), loadRecords()]);
    });
  const remove = () =>
    guarded(async () => {
      await unwrap(api.DELETE("/api/v1/auth-config/providers/{code}/", path));
      onDeleted();
    });
  const testSignIn = () =>
    guarded(async () => {
      const result = await unwrap(
        api.POST("/api/v1/auth-config/providers/{code}/test-sign-in/", path),
      );
      globalThis.location.assign(result.redirect_url);
    });

  const settings: [string, string][] = [
    [t("auth.fields.issuer"), provider.issuer],
    [t("auth.fields.discoveryUrl"), provider.discovery_url || t("auth.derived")],
    [t("auth.fields.clientId"), provider.client_id],
    [
      t("auth.fields.clientSecret"),
      provider.secret_set
        ? provider.secret_set_at
          ? t("auth.secretSetAt", { time: format.dateTime(provider.secret_set_at) })
          : t("auth.secretSet")
        : t("auth.secretMissing"),
    ],
    [t("auth.fields.tokenAuthMethod"), t(`auth.tokenMethods.${provider.token_auth_method}`)],
    [t("auth.fields.scopes"), provider.scopes],
    [t("auth.fields.audience"), provider.audience || t("auth.clientIdDefault")],
    [t("auth.fields.allowedDomains"), provider.allowed_domains.join(", ") || t("auth.anyDomain")],
    [t("auth.fields.allowSuperuser"), provider.allow_superuser ? t("auth.yes") : t("auth.no")],
    [
      t("auth.lastValidation"),
      provider.validated_at ? format.dateTime(provider.validated_at) : t("auth.never"),
    ],
    [
      t("auth.lastSignInTest"),
      provider.sign_in_tested_at ? format.dateTime(provider.sign_in_tested_at) : t("auth.never"),
    ],
  ];

  return (
    <Section
      title={t("auth.detailTitle", { name: provider.name })}
      description={stored ? undefined : t("auth.environmentHelp")}
      actions={
        <>
          <Button kind="tertiary" size="sm" disabled={testing} onClick={() => void runTest()}>
            {t("auth.actions.test")}
          </Button>
          <Button kind="tertiary" size="sm" onClick={testSignIn}>
            {t("auth.actions.testSignIn")}
          </Button>
          {stored && (
            <>
              <Button kind="secondary" size="sm" onClick={onEdit}>
                {t("auth.actions.edit")}
              </Button>
              {provider.enabled ? (
                <Button kind="danger--tertiary" size="sm" onClick={() => setConfirming("disable")}>
                  {t("actions.disable")}
                </Button>
              ) : (
                <>
                  <Button size="sm" disabled={!provider.validated_at} onClick={enable}>
                    {t("actions.enable")}
                  </Button>
                  <Button kind="danger--ghost" size="sm" onClick={() => setConfirming("delete")}>
                    {t("auth.actions.delete")}
                  </Button>
                </>
              )}
            </>
          )}
        </>
      }
    >
      {message && <Notice onClose={() => setMessage(null)}>{message}</Notice>}
      {stored && !provider.enabled && !provider.validated_at && (
        <Notice kind="info">{t("auth.enableNeedsTest")}</Notice>
      )}
      <h3>{t("auth.callback")}</h3>
      <p>{t("auth.callbackHelp")}</p>
      <CodeSnippet
        type="single"
        feedback={t("auth.copied")}
        aria-label={t("auth.callback")}
        copyButtonDescription={t("auth.copy")}
      >
        {provider.redirect_uri}
      </CodeSnippet>
      <h3>{t("auth.settings")}</h3>
      <Table size="sm">
        <TableBody>
          {settings.map(([label, value]) => (
            <TableRow key={label}>
              <TableHeader scope="row">{label}</TableHeader>
              <TableCell>{value}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {testing && <LoadingState label={t("auth.testing")} />}
      {latest && (
        <>
          <h3>{t("auth.latestTest")}</h3>
          <CheckList results={latest} />
        </>
      )}
      <h3>{t("auth.testHistory")}</h3>
      {!checks && <LoadingState />}
      {checks && checks.length === 0 && <EmptyState title={t("auth.noTests")} />}
      {checks && checks.length > 0 && (
        <Table size="sm">
          <TableHead>
            <TableRow>
              <TableHeader scope="col">{t("columns.when")}</TableHeader>
              <TableHeader scope="col">{t("auth.kind")}</TableHeader>
              <TableHeader scope="col">{t("auth.outcome")}</TableHeader>
              <TableHeader scope="col">{t("auth.failedChecks")}</TableHeader>
              <TableHeader scope="col">{t("columns.actor")}</TableHeader>
            </TableRow>
          </TableHead>
          <TableBody>
            {checks.map((c) => (
              <TableRow key={c.id}>
                <TableCell>{format.dateTime(c.run_at)}</TableCell>
                <TableCell>{t(`auth.kinds.${c.kind}`)}</TableCell>
                <TableCell>
                  <StatusTag
                    status={c.ok ? "ok" : "fail"}
                    tone={c.ok ? "success" : "danger"}
                    label={t(`auth.outcomes.${c.ok ? "ok" : "fail"}`)}
                  />
                </TableCell>
                <TableCell>
                  {c.results
                    .filter((r) => r.outcome === "fail")
                    .map((r) => t(`auth.checks.${r.check}`, { defaultValue: r.check }))
                    .join(", ") || "—"}
                </TableCell>
                <TableCell>{c.run_by}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <h3>{t("auth.changeHistory")}</h3>
      {!history && <LoadingState />}
      {history && history.length === 0 && <EmptyState title={t("auth.noChanges")} />}
      {history && history.length > 0 && (
        <Table size="sm">
          <TableHead>
            <TableRow>
              <TableHeader scope="col">{t("columns.when")}</TableHeader>
              <TableHeader scope="col">{t("columns.actor")}</TableHeader>
              <TableHeader scope="col">{t("columns.action")}</TableHeader>
              <TableHeader scope="col">{t("auth.changedFields")}</TableHeader>
            </TableRow>
          </TableHead>
          <TableBody>
            {history.map((h) => (
              <TableRow key={h.id}>
                <TableCell>{h.timestamp ? format.dateTime(h.timestamp) : "—"}</TableCell>
                <TableCell>{h.actor_username || t("auth.system")}</TableCell>
                <TableCell>
                  {t(`auth.actionNames.${h.action.replace("auth_config.", "")}`, {
                    defaultValue: h.action,
                  })}
                </TableCell>
                <TableCell>{Object.keys(h.changes).join(", ") || "—"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <ConfirmDialog
        open={confirming === "disable"}
        title={t("auth.confirmDisable.title")}
        confirmLabel={t("actions.disable")}
        danger
        onCancel={() => setConfirming(null)}
        onConfirm={() => {
          setConfirming(null);
          disable();
        }}
      >
        <p>{t("auth.confirmDisable.body", { count: provider.linked_identities })}</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={confirming === "delete"}
        title={t("auth.confirmDelete.title")}
        confirmLabel={t("auth.actions.delete")}
        danger
        onCancel={() => setConfirming(null)}
        onConfirm={() => {
          setConfirming(null);
          remove();
        }}
      >
        <p>{t("auth.confirmDelete.body")}</p>
      </ConfirmDialog>
    </Section>
  );
}

function ConfirmPasswordDialog({
  onConfirm,
  onCancel,
}: {
  onConfirm: (password: string) => Promise<void>;
  onCancel: () => void;
}) {
  const { t } = useTranslation("administration");
  const { t: tc } = useTranslation();
  const { t: ti } = useTranslation("identity");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await onConfirm(password);
    } catch (caught) {
      setError(errorText(caught, t("loadFailed")));
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      size="sm"
      modalHeading={t("auth.confirm.title")}
      primaryButtonText={t("auth.confirm.submit")}
      secondaryButtonText={tc("table.cancel")}
      closeButtonLabel={tc("dialog.close")}
      primaryButtonDisabled={busy || password === ""}
      onRequestSubmit={() => void submit()}
      onRequestClose={onCancel}
    >
      <p>{t("auth.confirm.body")}</p>
      <PasswordInput
        id="auth-config-password"
        labelText={t("auth.confirm.password")}
        autoComplete="current-password"
        value={password}
        invalid={error !== null}
        invalidText={error ?? ""}
        onChange={(event) => setPassword(event.target.value)}
        hidePasswordLabel={ti("password.hide")}
        showPasswordLabel={ti("password.show")}
      />
    </Modal>
  );
}

interface FormValues {
  code: string;
  name: string;
  issuer: string;
  discovery_url: string;
  client_id: string;
  client_secret: string;
  token_auth_method: TokenAuthMethod;
  scopes: string;
  audience: string;
  allowed_domains: string;
  allow_superuser: boolean;
}

function initialValues(provider: Provider | null): FormValues {
  return {
    code: provider?.code ?? "",
    name: provider?.name ?? "",
    issuer: provider?.issuer ?? "",
    discovery_url: provider?.discovery_url ?? "",
    client_id: provider?.client_id ?? "",
    client_secret: "",
    token_auth_method: provider?.token_auth_method ?? "client_secret_basic",
    scopes: provider?.scopes ?? "openid email profile",
    audience: provider?.audience ?? "",
    allowed_domains: provider?.allowed_domains.join(", ") ?? "",
    allow_superuser: provider?.allow_superuser ?? false,
  };
}

function ProviderForm({
  provider,
  onClose,
  onSaved,
}: {
  provider: Provider | null;
  onClose: () => void;
  onSaved: (code: string) => void;
}) {
  const { t } = useTranslation("administration");
  const { t: tc } = useTranslation();
  const { t: ti } = useTranslation("identity");
  const format = useFormatters();
  const [values, setValues] = useState<FormValues>(() => initialValues(provider));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof FormValues>(key: K, value: FormValues[K]) =>
    setValues((v) => ({ ...v, [key]: value }));

  async function submit() {
    setBusy(true);
    setErrors({});
    setFailure(null);
    const body: ProviderInput = {
      name: values.name,
      issuer: values.issuer.trim(),
      discovery_url: values.discovery_url.trim(),
      client_id: values.client_id.trim(),
      token_auth_method: values.token_auth_method,
      scopes: values.scopes,
      audience: values.audience.trim(),
      allowed_domains: values.allowed_domains
        .split(/[\s,]+/)
        .map((d) => d.trim())
        .filter(Boolean),
      allow_superuser: values.allow_superuser,
    };
    // Empty keeps the stored secret; it is never read back.
    if (values.client_secret !== "") body.client_secret = values.client_secret;
    try {
      if (provider) {
        await unwrap(
          api.PATCH("/api/v1/auth-config/providers/{code}/", {
            params: { path: { code: provider.code } },
            body,
          }),
        );
        onSaved(provider.code);
      } else {
        const created = await unwrap(
          api.POST("/api/v1/auth-config/providers/", { body: { ...body, code: values.code } }),
        );
        onSaved(created.code);
      }
    } catch (caught) {
      const found = caught instanceof ApiError ? caught.fields : {};
      setErrors(found);
      setFailure(
        Object.keys(found).length === 0 || found.checks ? errorText(caught, t("loadFailed")) : null,
      );
      setBusy(false);
    }
  }

  const text = (
    key: "code" | "name" | "issuer" | "discovery_url" | "client_id" | "scopes" | "audience",
    label: string,
    helper?: string,
  ) => (
    <TextInput
      id={`provider-${key}`}
      labelText={label}
      helperText={helper}
      value={values[key]}
      invalid={key in errors}
      invalidText={errors[key]}
      onChange={(event) => set(key, event.target.value)}
    />
  );

  return (
    <Modal
      open
      size="md"
      modalHeading={provider ? t("auth.form.editTitle", { name: provider.name }) : t("auth.add")}
      primaryButtonText={t("auth.form.save")}
      secondaryButtonText={tc("table.cancel")}
      closeButtonLabel={tc("dialog.close")}
      primaryButtonDisabled={busy}
      onRequestSubmit={() => void submit()}
      onRequestClose={onClose}
    >
      <form
        className="cm-form"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        {failure && <Notice>{failure}</Notice>}
        {!provider && text("code", t("auth.fields.code"), t("auth.help.code"))}
        {text("name", t("auth.fields.name"), t("auth.help.name"))}
        {text("issuer", t("auth.fields.issuer"), t("auth.help.issuer"))}
        {text("discovery_url", t("auth.fields.discoveryUrl"), t("auth.help.discoveryUrl"))}
        {text("client_id", t("auth.fields.clientId"))}
        <PasswordInput
          id="provider-client_secret"
          labelText={t("auth.fields.clientSecret")}
          helperText={
            provider?.secret_set_at
              ? t("auth.help.secretKeep", { time: format.dateTime(provider.secret_set_at) })
              : t("auth.help.secret")
          }
          autoComplete="new-password"
          value={values.client_secret}
          invalid={"client_secret" in errors}
          invalidText={errors.client_secret}
          onChange={(event) => set("client_secret", event.target.value)}
          hidePasswordLabel={ti("password.hide")}
          showPasswordLabel={ti("password.show")}
        />
        <Select
          id="provider-token_auth_method"
          labelText={t("auth.fields.tokenAuthMethod")}
          value={values.token_auth_method}
          onChange={(event) => {
            if (isTokenMethod(event.target.value)) set("token_auth_method", event.target.value);
          }}
        >
          {TOKEN_METHODS.map((m) => (
            <SelectItem key={m} value={m} text={t(`auth.tokenMethods.${m}`)} />
          ))}
        </Select>
        {text("scopes", t("auth.fields.scopes"), t("auth.help.scopes"))}
        {text("audience", t("auth.fields.audience"), t("auth.help.audience"))}
        <TextInput
          id="provider-allowed_domains"
          labelText={t("auth.fields.allowedDomains")}
          helperText={t("auth.help.allowedDomains")}
          value={values.allowed_domains}
          invalid={"allowed_domains" in errors}
          invalidText={errors.allowed_domains}
          onChange={(event) => set("allowed_domains", event.target.value)}
        />
        <Checkbox
          id="provider-allow_superuser"
          labelText={t("auth.fields.allowSuperuser")}
          helperText={t("auth.help.allowSuperuser")}
          checked={values.allow_superuser}
          onChange={(_event, { checked }) => set("allow_superuser", checked)}
        />
        {provider && <Notice kind="info">{t("auth.help.retest")}</Notice>}
      </form>
    </Modal>
  );
}
