/** Error carrying the HTTP status and the backend's stable error code. */
export class ApiError extends Error {
  status: number;
  code: string | null;

  constructor(message: string, status: number, code: string | null) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

function readCookie(name: string): string | null {
  const match = document.cookie.split("; ").find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

function newIdempotencyKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

async function request<T>(path: string, options: RequestInit | undefined, csrfCookie: string,
                          extraHeaders: Record<string, string>): Promise<T> {
  const method = (options?.method || "GET").toUpperCase();
  const csrf = UNSAFE.has(method) ? readCookie(csrfCookie) : null;
  const response = await fetch(path, {
    ...options,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
      ...extraHeaders,
      ...options?.headers,
    },
  });
  if (!response.ok) {
    const text = await response.text();
    let detail = text || `Request failed (${response.status})`;
    let code: string | null = null;
    try {
      const parsed = JSON.parse(text) as { detail?: string; code?: string; message?: string };
      code = parsed.code ?? null;
      detail = parsed.message && parsed.message !== parsed.code ? parsed.message : parsed.detail || detail;
    } catch {
      /* non-JSON error body: keep the raw text */
    }
    if (response.status === 401) window.dispatchEvent(new CustomEvent("st:unauthorized", { detail: path }));
    throw new ApiError(detail, response.status, code);
  }
  return response.json() as Promise<T>;
}

/** Resolves true once the user re-entered their credentials (POST /auth/reauthenticate succeeded). */
type ReauthHandler = () => Promise<boolean>;
let reauthHandler: ReauthHandler | null = null;

/** Installed by the app shell: privileged actions answered with REAUTHENTICATION_REQUIRED prompt for a step-up and
 *  are retried once. The server decides what needs a step-up; the client never skips it. */
export function setReauthHandler(handler: ReauthHandler | null): void {
  reauthHandler = handler;
}

/** Core API (session cookie + synchronizer CSRF token from the st_csrf cookie). */
export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  try {
    return await request<T>(path, options, "st_csrf", {});
  } catch (err) {
    if (err instanceof ApiError && err.code === "REAUTHENTICATION_REQUIRED" && reauthHandler && await reauthHandler()) {
      return request<T>(path, options, "st_csrf", {});
    }
    throw err;
  }
}

/** Provider API (separate provider session; every mutation carries a fresh Idempotency-Key). */
export async function providerApi<T>(path: string, options?: RequestInit, idempotencyKey?: string): Promise<T> {
  const method = (options?.method || "GET").toUpperCase();
  const headers: Record<string, string> = UNSAFE.has(method)
    ? { "Idempotency-Key": idempotencyKey || newIdempotencyKey() }
    : {};
  return request<T>(`/api/provider/v1${path}`, options, "st_provider_csrf", headers);
}
