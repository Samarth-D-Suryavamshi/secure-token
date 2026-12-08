import { FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, providerApi } from "../api";
import { InsuranceShieldIcon, RefreshIcon } from "../components/Icons";
import { statusBadgeClass } from "../components/poolStatus";

type Me = { provider_org_id: string; provider_user_id: string; kind: string; roles: string[] };
type ClaimSummary = {
  claim_id: string; status: string; state_version: number; reason_code: string | null; deadline_at: string;
  submitted_at: string; export_id: string; credit_quantity: number | null; decision_notified_at: string | null;
  claimant_id?: string; category?: string; requires_two_person?: boolean; reserve_debit?: string | null;
  currency?: string | null; assigned_reviewers?: string[];
  appeal: { appeal_id: string; status: string; state_version: number; deadline_at: string; assigned_reviewers: string[] } | null;
};
type ClaimDetail = ClaimSummary & {
  gates?: Record<string, string>;
  manual_triggers?: string[];
  score?: Record<string, string | null>;
  transitions?: { from: string | null; to: string; state_version: number; reason: string | null; actor_type: string; at: string }[];
  decisions?: { decision_id: string; kind: string; outcome: string; decided_by: string; decider_type: string; rationale: string; excluded_call_refs: string[] }[];
  calculation_lines?: { call_ref: string; category: string; tokens: number; eligible: boolean; exclusion_reason: string | null; cost: string }[];
};
type PolicyView = { policy_version_id: string; version_no: number; state: string; state_version: number; policy_hash: string | null; author_id: string; approver_id: string | null };
type LedgerEntry = { entry_id: string; account: string; entry_type: string; claim_id: string | null; reserve_delta: string; credit_delta: number; currency: string; created_at: string };
type AuditEntry = { event_id: string; action: string; entity_type: string; entity_id: string | null; result_code: string; actor_type: string; occurred_at: string };
type Tab = "claims" | "policies" | "ledger" | "audit";

const REVIEWERS = ["CLAIM_REVIEWER", "SENIOR_REVIEWER"];
const OVERSIGHT = ["PROVIDER_ORG_OWNER", "POOL_ADMIN", "POOL_AUDITOR"];

/** External provider portal (child 16 §D). Every rule is enforced server-side; the UI only reflects it. */
export function ProviderPortal() {
  const [me, setMe] = useState<Me | null>(null);
  const [checked, setChecked] = useState(false);
  const [banner, setBanner] = useState<{ text: string; isError: boolean } | null>(null);
  const notify = useCallback((text: string, isError = false) => setBanner({ text, isError }), []);
  const fail = useCallback((err: unknown, fallback: string) => {
    notify(err instanceof ApiError && err.code ? `${err.code}: ${err.message}` : err instanceof Error ? err.message : fallback, true);
  }, [notify]);

  useEffect(() => {
    providerApi<Me>("/me").then(setMe).catch(() => setMe(null)).finally(() => setChecked(true));
  }, []);

  if (!checked) return null;
  if (!me) return <ProviderSignIn onSignedIn={setMe} />;
  return <ProviderWorkspace me={me} banner={banner} setBanner={setBanner} notify={notify} fail={fail}
                            onSignOut={async () => { await providerApi("/auth/logout", { method: "POST" }).catch(() => null); setMe(null); }} />;
}

function ProviderSignIn({ onSignedIn }: { onSignedIn: (me: Me) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await providerApi("/auth/login", { method: "POST", body: JSON.stringify({ email: form.get("email"), password: form.get("password") }) });
      onSignedIn(await providerApi<Me>("/me"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="gemini-shell">
      <div className="gemini-main">
        <main className="copilot-scroll">
          <div className="copilot-container">
            <section className="welcome-hero" aria-label="Provider sign in">
              <h1 className="welcome-title">Provider Portal</h1>
              <p className="welcome-subtitle">Simulated insurance provider · synthetic data only</p>
              <div className="assistant-row">
                <div className="assistant-avatar"><InsuranceShieldIcon /></div>
                <div className="assistant-card">
                  {error && <div className="status-banner error" role="alert"><span>{error}</span></div>}
                  <form className="inline-form" onSubmit={submit}>
                    <input className="field" name="email" type="email" placeholder="Provider email" autoComplete="username" required />
                    <input className="field" name="password" type="password" placeholder="Password" autoComplete="current-password" required />
                    <button type="submit" className="btn-primary" disabled={busy}>{busy ? "Signing in..." : "Sign in"}</button>
                  </form>
                  <p className="muted-text">Provider accounts are separate from Secure Token accounts. Demo tenants are created with
                    {" "}<code className="md-inline-code">python -m src.st_app.bootstrap seed-pool-demo</code>.</p>
                </div>
              </div>
            </section>
          </div>
        </main>
      </div>
    </div>
  );
}

type WorkspaceProps = {
  me: Me;
  banner: { text: string; isError: boolean } | null;
  setBanner: (b: { text: string; isError: boolean } | null) => void;
  notify: (text: string, isError?: boolean) => void;
  fail: (err: unknown, fallback: string) => void;
  onSignOut: () => Promise<void>;
};

function ProviderWorkspace({ me, banner, setBanner, notify, fail, onSignOut }: WorkspaceProps) {
  const has = (...roles: string[]) => roles.some((r) => me.roles.includes(r));
  const tabs: { key: Tab; label: string; visible: boolean }[] = [
    { key: "claims", label: "Claims", visible: true },
    { key: "policies", label: "Policies", visible: has("POLICY_AUTHOR", "POLICY_APPROVER", "POOL_ADMIN", "PROVIDER_ORG_OWNER", "POOL_AUDITOR") },
    { key: "ledger", label: "Ledger", visible: has(...OVERSIGHT) },
    { key: "audit", label: "Audit", visible: has(...OVERSIGHT) },
  ];
  const [tab, setTab] = useState<Tab>("claims");
  const [reloadKey, setReloadKey] = useState(0);

  return (
    <div className="gemini-shell">
      <div className="gemini-main">
        <header className="gemini-topbar">
          <div className="topbar-brand">
            <InsuranceShieldIcon />
            <span className="brand-title">Provider Portal</span>
            <span className="brand-pill">org {me.provider_org_id.slice(0, 8)}…</span>
            <span className="badge warn">SIMULATION</span>
          </div>
          <div className="topbar-actions">
            {me.roles.map((role) => <span key={role} className="badge accent">{role}</span>)}
            <button type="button" className="icon-btn" title="Refresh" aria-label="Refresh" onClick={() => setReloadKey((k) => k + 1)}>
              <RefreshIcon />
            </button>
            <button type="button" className="btn-secondary" onClick={() => void onSignOut()}>Sign out</button>
          </div>
        </header>
        {banner && (
          <div className={`status-banner ${banner.isError ? "error" : "info"}`} role="alert">
            <span>{banner.text}</span>
            <button type="button" className="collapse-toggle" onClick={() => setBanner(null)}>Dismiss</button>
          </div>
        )}
        <main className="copilot-scroll">
          <div className="copilot-container">
            <div className="field-row" style={{ gap: "8px", marginBottom: "12px" }}>
              {tabs.filter((t) => t.visible).map((t) => (
                <button key={t.key} type="button" className={`field ${tab === t.key ? "btn-primary" : "btn-secondary"}`} onClick={() => setTab(t.key)}>
                  {t.label}
                </button>
              ))}
            </div>
            {tab === "claims" && <ClaimsView key={`c${reloadKey}`} me={me} has={has} notify={notify} fail={fail} />}
            {tab === "policies" && <PoliciesView key={`p${reloadKey}`} has={has} notify={notify} fail={fail} />}
            {tab === "ledger" && <LedgerView key={`l${reloadKey}`} fail={fail} />}
            {tab === "audit" && <AuditView key={`a${reloadKey}`} fail={fail} />}
          </div>
        </main>
      </div>
    </div>
  );
}

type ViewProps = { notify: (t: string, e?: boolean) => void; fail: (err: unknown, fallback: string) => void; has: (...r: string[]) => boolean };

function ClaimsView({ me, has, notify, fail }: ViewProps & { me: Me }) {
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [detail, setDetail] = useState<ClaimDetail | null>(null);

  const load = useCallback(async () => {
    try {
      setClaims(await providerApi<ClaimSummary[]>("/claims"));
    } catch (err) {
      fail(err, "Unable to load claims");
    }
  }, [fail]);
  const open = useCallback(async (claimId: string) => {
    try {
      setDetail(await providerApi<ClaimDetail>(`/claims/${claimId}`));
    } catch (err) {
      fail(err, "Unable to load claim");
    }
  }, [fail]);
  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const act = async (path: string, body: object, success: string) => {
    try {
      await providerApi(path, { method: "POST", body: JSON.stringify(body) });
      notify(success);
      await load();
      if (detail) await open(detail.claim_id);
    } catch (err) {
      fail(err, "Action failed");
    }
  };

  const fileClaim = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const created = await providerApi<ClaimSummary>("/claims", {
        method: "POST", body: JSON.stringify({ export_id: form.get("export_id"), claim_token: form.get("claim_token") }),
      });
      notify(`Claim filed: ${created.status}`);
      await load();
      await open(created.claim_id);
    } catch (err) {
      fail(err, "Claim submission failed");
    }
  };

  const list = (s: string | null | undefined) => (s || "").split(",").map((x) => x.trim()).filter(Boolean);
  const assignedToMe = detail?.assigned_reviewers?.includes(me.provider_user_id);
  const appealAssigned = detail?.appeal?.assigned_reviewers.includes(me.provider_user_id);
  const isClaimant = detail && !detail.claimant_id;

  return (
    <>
      {has("CLAIMANT") && (
        <div className="drawer-section">
          <h3>File a claim</h3>
          <p className="muted-text">Use the export id and one-time claim token issued by Secure Token after consent.</p>
          <form className="inline-form" onSubmit={fileClaim}>
            <div className="field-row">
              <input className="field" name="export_id" placeholder="Export id" required />
              <input className="field" name="claim_token" type="password" placeholder="Claim token" autoComplete="off" required />
            </div>
            <button type="submit" className="btn-primary">Submit claim</button>
          </form>
        </div>
      )}

      <div className="drawer-section">
        <div className="card-header">
          <h3>{has(...REVIEWERS) && !has(...OVERSIGHT) ? "My review queue" : "Claims"}</h3>
          <span className="badge">{claims.length}</span>
        </div>
        {claims.length === 0 ? <p className="muted-text">No claims visible to you.</p> : (
          <div className="sub-list">
            {claims.map((claim) => (
              <div key={claim.claim_id} className="sub-item" style={{ cursor: "pointer" }} onClick={() => void open(claim.claim_id)}>
                <div className="card-header">
                  <span>{claim.claim_id.slice(0, 8)}… {claim.category ? `· ${claim.category}` : ""}</span>
                  <span className={statusBadgeClass(claim.status)}>{claim.status}</span>
                </div>
                <p className="muted-text">
                  {claim.reason_code ?? ""} · submitted {new Date(claim.submitted_at).toLocaleString()}
                  {claim.credit_quantity != null ? ` · ${claim.credit_quantity} simulated credits` : ""}
                  {claim.requires_two_person ? " · two-person review" : ""}
                </p>
              </div>
            ))}
          </div>
        )}
      </div>

      {detail && (
        <div className="drawer-section">
          <div className="card-header">
            <h3>Claim {detail.claim_id.slice(0, 8)}…</h3>
            <span className={statusBadgeClass(detail.status)}>{detail.status} · v{detail.state_version}</span>
          </div>
          <p className="muted-text">
            Reason {detail.reason_code ?? "—"} · deadline {new Date(detail.deadline_at).toLocaleString()}
            {detail.reserve_debit ? ` · reserve debit ${detail.reserve_debit} ${detail.currency ?? ""} (simulated)` : ""}
          </p>
          {detail.score && (
            <div className="btn-row">
              {Object.entries(detail.score).map(([k, v]) => <span key={k} className="badge">{k} {v ?? "—"}</span>)}
            </div>
          )}
          {detail.gates && (
            <div className="btn-row">
              {Object.entries(detail.gates).map(([gate, state]) => (
                <span key={gate} className={state === "PASS" ? "badge ok" : state === "FAIL" ? "badge err" : "badge warn"}>{gate}</span>
              ))}
            </div>
          )}
          {detail.manual_triggers && detail.manual_triggers.length > 0 && (
            <p className="muted-text">Review triggers: {detail.manual_triggers.join(" · ")}</p>
          )}
          {detail.calculation_lines && (
            <pre className="code-block">
              {detail.calculation_lines.map((l) => `${l.call_ref} ${l.category} ${l.tokens} ${l.eligible ? "eligible" : l.exclusion_reason} ${l.cost}`).join("\n")}
            </pre>
          )}
          {detail.transitions && (
            <div className="sub-list">
              {detail.transitions.map((t) => (
                <div key={t.state_version} className="sub-item">
                  <span className="muted-text">v{t.state_version} {t.from ?? "∅"} → {t.to} · {t.reason ?? ""} · {t.actor_type} · {new Date(t.at).toLocaleString()}</span>
                </div>
              ))}
            </div>
          )}
          {detail.decisions && detail.decisions.length > 0 && (
            <div className="sub-list">
              {detail.decisions.map((d) => (
                <div key={d.decision_id} className="sub-item">
                  <span className="muted-text">{d.kind} {d.outcome} · {d.decider_type} · {d.rationale}</span>
                </div>
              ))}
            </div>
          )}

          {assignedToMe && ["MANUAL_REVIEW", "ESCALATED"].includes(detail.status) && (
            <form className="inline-form" onSubmit={(event) => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              void act(`/claims/${detail.claim_id}/decision`, {
                outcome: form.get("outcome"), rationale: form.get("rationale"), evidence_refs: list(String(form.get("refs"))),
                excluded_call_refs: list(String(form.get("excluded"))), expected_state_version: detail.state_version,
              }, "Decision recorded");
            }}>
              <h3>Review decision</h3>
              <select className="field" name="outcome" aria-label="Decision outcome" defaultValue="APPROVE">
                {["APPROVE", "PARTIAL_APPROVE", "REJECT", "WITHHOLD"].map((o) => <option key={o} value={o}>{o}</option>)}
              </select>
              <textarea className="field" name="rationale" placeholder="Rationale (required)" required />
              <div className="field-row">
                <input className="field" name="refs" placeholder="Evidence refs (comma separated)" required />
                <input className="field" name="excluded" placeholder="Excluded call refs (partial approval)" />
              </div>
              <div className="btn-row">
                <button type="submit" className="btn-primary">Record decision</button>
                <button type="button" className="btn-secondary" onClick={() => void act(`/claims/${detail.claim_id}/request-information`, {
                  reason: "Additional evidence required", categories: ["FAILURE_ATTRIBUTION"], expected_state_version: detail.state_version,
                }, "Information requested")}>Request information</button>
              </div>
            </form>
          )}

          {has("POOL_ADMIN", "PROVIDER_ORG_OWNER") && ["MANUAL_REVIEW", "REVIEW_QUEUE_UNASSIGNED", "ESCALATED", "APPEAL_REVIEW"].includes(detail.status) && (
            <form className="inline-form" onSubmit={(event) => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              void act(`/claims/${detail.claim_id}/assign`, { reviewer_id: form.get("reviewer"), appeal_id: detail.appeal?.appeal_id ?? null }, "Reviewer assigned");
            }}>
              <div className="field-row">
                <input className="field" name="reviewer" placeholder="Reviewer user id" required />
                <button type="submit" className="btn-secondary">Assign reviewer</button>
              </div>
            </form>
          )}

          {isClaimant && detail.status === "MORE_INFO_REQUESTED" && (
            <form className="inline-form" onSubmit={(event) => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              void act(`/claims/${detail.claim_id}/respond-information`, { statement: form.get("statement"), expected_state_version: detail.state_version }, "Response sent");
            }}>
              <textarea className="field" name="statement" placeholder="Your response to the reviewer" required />
              <button type="submit" className="btn-primary">Send response</button>
            </form>
          )}

          {isClaimant && ["SETTLED", "REJECTED", "WITHHELD"].includes(detail.status) && !detail.appeal && (
            <form className="inline-form" onSubmit={(event) => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              void act(`/claims/${detail.claim_id}/appeals`, { grounds: form.get("grounds") }, "Appeal submitted");
            }}>
              <h3>Appeal (72 hours from decision)</h3>
              <textarea className="field" name="grounds" placeholder="Grounds for appeal" required />
              <button type="submit" className="btn-primary">Submit appeal</button>
            </form>
          )}

          {isClaimant && ["SUBMITTED", "MANUAL_REVIEW", "REVIEW_QUEUE_UNASSIGNED", "MORE_INFO_REQUESTED"].includes(detail.status) && (
            <button type="button" className="btn-danger" onClick={() => void act(`/claims/${detail.claim_id}/withdraw`, { expected_state_version: detail.state_version }, "Claim withdrawn")}>
              Withdraw claim
            </button>
          )}

          {detail.appeal && (
            <div className="sub-item">
              <div className="card-header">
                <span>Appeal {detail.appeal.appeal_id.slice(0, 8)}…</span>
                <span className={statusBadgeClass(detail.appeal.status)}>{detail.appeal.status}</span>
              </div>
              {appealAssigned && ["APPEAL_REVIEW", "ESCALATED"].includes(detail.appeal.status) && (
                <form className="inline-form" onSubmit={(event) => {
                  event.preventDefault();
                  const form = new FormData(event.currentTarget);
                  void act(`/appeals/${detail.appeal!.appeal_id}/votes`, {
                    outcome: form.get("outcome"), rationale: form.get("rationale"), excluded_call_refs: list(String(form.get("excluded"))),
                    expected_state_version: detail.appeal!.state_version,
                  }, "Appeal vote recorded");
                }}>
                  <select className="field" name="outcome" aria-label="Appeal outcome" defaultValue="UPHELD">
                    {["UPHELD", "CHANGED", "PARTIALLY_CHANGED", "RETURNED_FOR_INFORMATION", "DISMISSED_DUPLICATE"].map((o) => <option key={o} value={o}>{o}</option>)}
                  </select>
                  <textarea className="field" name="rationale" placeholder="Independent rationale (required)" required />
                  <input className="field" name="excluded" placeholder="Excluded call refs (partial change)" />
                  <button type="submit" className="btn-primary">Record appeal vote</button>
                </form>
              )}
            </div>
          )}
        </div>
      )}
    </>
  );
}

function PoliciesView({ has, notify, fail }: ViewProps) {
  const [policies, setPolicies] = useState<PolicyView[]>([]);
  const load = useCallback(async () => {
    try {
      setPolicies(await providerApi<PolicyView[]>("/policies"));
    } catch (err) {
      fail(err, "Unable to load policies");
    }
  }, [fail]);
  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);
  const transition = async (policy: PolicyView, action: string) => {
    try {
      await providerApi(`/policies/${policy.policy_version_id}/${action}`, { method: "POST", body: JSON.stringify({ expected_state_version: policy.state_version }) });
      notify(`Policy ${action}d`);
      await load();
    } catch (err) {
      fail(err, `Policy ${action} failed`);
    }
  };
  const draft = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const config = JSON.parse(String(form.get("config"))) as object;
      await providerApi("/policies", { method: "POST", body: JSON.stringify({ name: form.get("name"), config }) });
      notify("Draft policy created");
      await load();
    } catch (err) {
      fail(err, "Draft creation failed (configuration must be valid JSON)");
    }
  };
  return (
    <>
      <div className="drawer-section">
        <h3>Policy versions</h3>
        <p className="muted-text">Author and approver must be different people. Content is hashed at submission and cannot change after.</p>
        <div className="sub-list">
          {policies.map((p) => (
            <div key={p.policy_version_id} className="sub-item">
              <div className="card-header">
                <span>v{p.version_no} · {p.policy_hash ? `${p.policy_hash.slice(0, 12)}…` : "unsubmitted"}</span>
                <span className={statusBadgeClass(p.state)}>{p.state}</span>
              </div>
              <div className="btn-row">
                {p.state === "DRAFT" && has("POLICY_AUTHOR") && <button type="button" className="btn-secondary" onClick={() => void transition(p, "submit")}>Submit</button>}
                {p.state === "SUBMITTED" && has("POLICY_APPROVER") && <button type="button" className="btn-secondary" onClick={() => void transition(p, "approve")}>Approve</button>}
                {p.state === "APPROVED" && has("POOL_ADMIN", "PROVIDER_ORG_OWNER") && <button type="button" className="btn-primary" onClick={() => void transition(p, "activate")}>Activate</button>}
                {p.state === "ACTIVE" && has("POOL_ADMIN", "PROVIDER_ORG_OWNER") && <button type="button" className="btn-danger" onClick={() => void transition(p, "disable")}>Disable</button>}
              </div>
            </div>
          ))}
        </div>
      </div>
      {has("POLICY_AUTHOR") && (
        <div className="drawer-section">
          <h3>New draft</h3>
          <form className="inline-form" onSubmit={draft}>
            <input className="field" name="name" placeholder="Policy name" required />
            <textarea className="field" name="config" placeholder="Policy configuration JSON (thresholds fixed by policy v1.0)" required />
            <button type="submit" className="btn-primary">Create draft</button>
          </form>
        </div>
      )}
    </>
  );
}

function LedgerView({ fail }: { fail: ViewProps["fail"] }) {
  const [entries, setEntries] = useState<LedgerEntry[]>([]);
  const [balanced, setBalanced] = useState<boolean | null>(null);
  useEffect(() => {
    Promise.all([providerApi<LedgerEntry[]>("/ledger"), providerApi<{ balanced: boolean }>("/reconciliation")])
      .then(([rows, recon]) => { setEntries(rows); setBalanced(recon.balanced); })
      .catch((err) => fail(err, "Unable to load ledger"));
  }, [fail]);
  return (
    <div className="drawer-section">
      <div className="card-header">
        <h3>Simulated ledger (append-only)</h3>
        {balanced !== null && <span className={balanced ? "badge ok" : "badge err"}>{balanced ? "Reconciled" : "Drift detected"}</span>}
      </div>
      <pre className="code-block">
        {entries.map((e) => `${new Date(e.created_at).toISOString()} ${e.account.padEnd(15)} ${e.entry_type.padEnd(22)} ${e.reserve_delta.padStart(14)} ${String(e.credit_delta).padStart(9)} ${e.currency} ${e.claim_id?.slice(0, 8) ?? ""}`).join("\n") || "No entries"}
      </pre>
    </div>
  );
}

function AuditView({ fail }: { fail: ViewProps["fail"] }) {
  const [events, setEvents] = useState<AuditEntry[]>([]);
  useEffect(() => {
    providerApi<AuditEntry[]>("/audit/events").then(setEvents).catch((err) => fail(err, "Unable to load audit events"));
  }, [fail]);
  return (
    <div className="drawer-section">
      <h3>Audit events</h3>
      <div className="sub-list">
        {events.map((e) => (
          <div key={e.event_id} className="sub-item">
            <span className="muted-text">{new Date(e.occurred_at).toLocaleString()} · {e.actor_type} · {e.action} · {e.entity_type} {e.entity_id?.slice(0, 8) ?? ""} · {e.result_code}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
