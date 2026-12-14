import i18n from "@/shared/i18n";

export class ApiError extends Error {
  readonly status: number;
  /** First validation message per field, as returned by DRF ({"field": ["message"]}). */
  readonly fields: Record<string, string>;

  constructor(status: number, message: string, fields: Record<string, string> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.fields = fields;
  }
}

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export function readCookie(name: string): string | undefined {
  const prefix = `${name}=`;
  return document.cookie
    .split("; ")
    .find((entry) => entry.startsWith(prefix))
    ?.slice(prefix.length);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

// The backend localizes its messages from Accept-Language; surface the first one it returns.
// Business-rule errors that concern no single field arrive as a plain list of messages.
function extractMessage(body: unknown): string | undefined {
  if (Array.isArray(body)) return typeof body[0] === "string" ? body[0] : undefined;
  if (!isRecord(body)) return undefined;
  if (typeof body.detail === "string") return body.detail;
  for (const value of Object.values(body)) {
    if (Array.isArray(value) && typeof value[0] === "string") return value[0];
  }
  return undefined;
}

function extractFields(body: unknown): Record<string, string> {
  const fields: Record<string, string> = {};
  if (!isRecord(body)) return fields;
  for (const [key, value] of Object.entries(body)) {
    if (key === "detail" || key === "non_field_errors") continue;
    if (Array.isArray(value) && typeof value[0] === "string") fields[key] = value[0];
    else if (typeof value === "string") fields[key] = value;
  }
  return fields;
}

/** The `ApiError` for a failed response with the given (parsed) body. */
export function apiErrorFrom(status: number, body: unknown): ApiError {
  return new ApiError(
    status,
    extractMessage(body) ?? i18n.t("errors.generic"),
    extractFields(body),
  );
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
}

function encodeBody(body: unknown): BodyInit | undefined {
  if (body === undefined) return undefined;
  return body instanceof FormData ? body : JSON.stringify(body);
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Accept-Language": i18n.language,
  };
  const isForm = options.body instanceof FormData;
  if (options.body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (!SAFE_METHODS.has(method)) {
    const token = readCookie("csrftoken");
    if (token) headers["X-CSRFToken"] = token;
  }

  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      body: encodeBody(options.body),
    });
  } catch {
    throw new ApiError(0, i18n.t("errors.network"));
  }

  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => undefined);
  if (!response.ok) throw apiErrorFrom(response.status, body);
  return body as T;
}
