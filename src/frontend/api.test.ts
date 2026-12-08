import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, providerApi } from "./api";
import { statusBadgeClass } from "./components/poolStatus";

type Captured = { url: string; init: RequestInit };

function stub(status = 200, body: unknown = { ok: true }) {
  const calls: Captured[] = [];
  vi.stubGlobal("document", { cookie: "st_csrf=core-token; st_provider_csrf=provider-token" });
  vi.stubGlobal("window", { dispatchEvent: vi.fn() });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return new Response(JSON.stringify(body), { status });
  }));
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("sends the Core CSRF token only on unsafe methods", async () => {
    const calls = stub();
    await api("/api/v1/me");
    await api("/api/v1/projects", { method: "POST", body: "{}" });
    expect((calls[0].init.headers as Record<string, string>)["X-CSRF-Token"]).toBeUndefined();
    expect((calls[1].init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("core-token");
  });

  it("prefixes provider calls, uses the provider CSRF cookie and a fresh idempotency key", async () => {
    const calls = stub();
    await providerApi("/claims", { method: "POST", body: "{}" });
    await providerApi("/claims", { method: "POST", body: "{}" });
    const [first, second] = calls.map((c) => c.init.headers as Record<string, string>);
    expect(calls[0].url).toBe("/api/provider/v1/claims");
    expect(first["X-CSRF-Token"]).toBe("provider-token");
    expect(first["Idempotency-Key"]).toBeTruthy();
    expect(first["Idempotency-Key"]).not.toBe(second["Idempotency-Key"]);
  });

  it("surfaces stable error codes and announces expired sessions", async () => {
    stub(401, { detail: "Error:AUTHENTICATION_REQUIRED", code: "AUTHENTICATION_REQUIRED", message: "AUTHENTICATION_REQUIRED" });
    const error = await api("/api/v1/me").catch((err: unknown) => err);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(401);
    expect((error as ApiError).code).toBe("AUTHENTICATION_REQUIRED");
  });
});

describe("pool status badges", () => {
  it("maps outcomes onto the existing badge styles", () => {
    expect(statusBadgeClass("SETTLED")).toBe("badge ok");
    expect(statusBadgeClass("SETTLEMENT_BLOCKED")).toBe("badge err");
    expect(statusBadgeClass("MANUAL_REVIEW")).toBe("badge warn");
    expect(statusBadgeClass("SETTLEMENT_PENDING")).toBe("badge accent");
  });
});
