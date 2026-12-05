import { FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { ActiveDrawer, Project, RoutingDecision, Task } from "../types";
import { CloseIcon, InsuranceShieldIcon, SettingsIcon } from "./Icons";
import { repositorySourcePayload } from "../repositorySource";

type TopBarDrawersProps = {
  drawer: ActiveDrawer;
  onClose: () => void;
  activeProject: Project | null;
  activeTask: Task | null;
  routingPolicy: "fixed" | "cost_transfer";
  executionClass: "CENTRAL" | "LOCAL";
  onChangeRoutingConfig: (policy: "fixed" | "cost_transfer", executionClass: "CENTRAL" | "LOCAL") => void;
  onDecideRoute: (policy: "fixed" | "cost_transfer", executionClass: "CENTRAL" | "LOCAL") => Promise<RoutingDecision | null>;
  onRefresh: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
  poolSummary: { funded: string; paid: string; available: string; payout_count: number; claims_count: number; pending_review_count: number; open_investigations: number; pending_appeals: number; evaluation_count: number; evaluator_tokens: number; simulated: boolean } | null;
};

export function TopBarDrawers({
  drawer,
  onClose,
  activeProject,
  activeTask,
  routingPolicy,
  executionClass,
  onChangeRoutingConfig,
  onDecideRoute,
  onRefresh,
  onNotify,
  poolSummary,
}: TopBarDrawersProps) {
  const [claims, setClaims] = useState<Array<Record<string, unknown>>>([]);
  const [investigations, setInvestigations] = useState<Array<Record<string, unknown>>>([]);
  const [claimResult, setClaimResult] = useState<{ claim_id: string; status: string; user_id?: string } | null>(null);
  const [claimEvaluation, setClaimEvaluation] = useState<{ evaluation_status: string; recommendation: string; confidence: number | null; error_message: string | null; model: string; model_version: string | null; input_tokens: number | null; output_tokens: number | null; latency_ms: number | null; output_json: Record<string, unknown> } | null>(null);
  const [appealStatus, setAppealStatus] = useState<string | null>(null);
  const [registering, setRegistering] = useState(false);

  const refreshInsuranceRecords = useCallback(async () => {
    const records = await api<{ claims: Array<Record<string, unknown>>; investigations: Array<Record<string, unknown>> }>(
      "/api/insurance/dashboard/records",
    ).catch(() => ({ claims: [], investigations: [] }));
    setClaims(records.claims);
    setInvestigations(records.investigations);
  }, []);

  useEffect(() => {
    if (drawer !== "claim") return;
    const timer = window.setTimeout(() => {
      void refreshInsuranceRecords();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [drawer, poolSummary?.claims_count, poolSummary?.open_investigations, refreshInsuranceRecords]);

  if (drawer === "none") return null;

  const submitProject = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setRegistering(true);
    try {
      const displayName = String(form.get("displayName") || "Local User").trim() || "Local User";
      const user = await api<{ user_id: string }>(`/api/users?display_name=${encodeURIComponent(displayName)}`, {
        method: "POST",
      });
      const repositorySource = String(form.get("repository") || "").trim();
      await api("/api/projects", {
        method: "POST",
        body: JSON.stringify({
          owner_user_id: user.user_id,
          name: form.get("name"),
          ...repositorySourcePayload(repositorySource),
          is_authorized: form.get("authorized") === "on",
        }),
      });
      onNotify("Workspace project registered");
      await onRefresh();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Project registration failed", true);
    } finally {
      setRegistering(false);
    }
  };

  const submitClaim = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const created = await api<{ claim_id: string; status: string }>("/api/claims", {
        method: "POST",
        body: JSON.stringify({
          user_id: form.get("user"),
          claimant_id: form.get("user"),
          task_id: form.get("task"),
          idempotency_key: form.get("key"),
          evidence_hash: form.get("evidence"),
          policy_id: form.get("policy"),
          coverage_limit: form.get("coverage"),
          deductible: form.get("deductible"),
          requirement: activeTask?.raw_request || undefined,
          reason: form.get("reason"),
          claimant_statement: form.get("statement"),
          response_text: form.get("response"),
          evidence: form.get("statement"),
        }),
      });
      const evaluation = await api<{ evaluation_status: string; recommendation: string; confidence: number | null; error_message: string | null; model: string; model_version: string | null; input_tokens: number | null; output_tokens: number | null; latency_ms: number | null; output_json: Record<string, unknown> }>(`/api/claims/${created.claim_id}/evaluate`, { method: "POST" });
      const latest = await api<{ claim_id: string; status: string; user_id: string }>(`/api/claims/${created.claim_id}`);
      setClaimResult(latest);
      setClaimEvaluation(evaluation);
      setAppealStatus(null);
      await onRefresh();
      await refreshInsuranceRecords();
      onNotify(`Claim evaluation recorded (${latest.status})`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Claim submission failed", true);
    }
  };

  const simulateSettlement = async () => {
    if (!claimResult) return;
    try {
      const res = await api<{ claim_id: string; status: string; amount: string; simulated: boolean }>(
        `/api/claims/${claimResult.claim_id}/simulate-settlement`,
        { method: "POST" },
      );
      setClaimResult({ ...claimResult, claim_id: res.claim_id, status: res.status });
      onNotify(`Simulated settlement completed: ${res.amount} (${res.status})`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Simulated settlement failed", true);
    }
  };

  const submitAppeal = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!claimResult?.user_id) return;
    const form = new FormData(event.currentTarget);
    try {
      const appeal = await api<{ status: string }>(`/api/claims/${claimResult.claim_id}/appeals`, {
        method: "POST",
        body: JSON.stringify({
          user_id: claimResult.user_id,
          idempotency_key: `appeal-${claimResult.claim_id.slice(0, 24)}`,
          statement: form.get("appeal_statement"),
          evidence_refs: [],
        }),
      });
      setAppealStatus(appeal.status);
      const latest = await api<{ claim_id: string; status: string; user_id: string }>(`/api/claims/${claimResult.claim_id}`);
      setClaimResult(latest);
      await onRefresh();
      onNotify("Appeal submitted for review");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Appeal submission failed", true);
    }
  };

  return (
    <div className="drawer-backdrop" onClick={onClose} role="dialog" aria-modal="true">
      <div className="drawer-panel" onClick={(event) => event.stopPropagation()}>
        <div className="drawer-header">
          <h2>
            {drawer === "claim" ? (
              <>
                <InsuranceShieldIcon />
                <span>Simulated Insurance Claim</span>
              </>
            ) : (
              <>
                <SettingsIcon />
                <span>Settings &amp; Workspace</span>
              </>
            )}
          </h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close panel">
            <CloseIcon />
          </button>
        </div>

        <div className="drawer-body">
          {drawer === "claim" ? (
            <>
              <div className="drawer-section">
                <div className="card-header">
                  <h3>Submit simulated claim</h3>
                  <span className="badge warn">Simulated Pool</span>
                </div>
                <p className="muted-text">
                  Read-only Core evidence boundary. Requires the 64-character Core evidence SHA-256 hash and cannot settle real funds or mutate Core task outcomes.
                </p>
                {poolSummary && <p className="muted-text">Pool available: {poolSummary.available} simulated credits · Paid claims: {poolSummary.payout_count} · Claims: {poolSummary.claims_count} · Needs review: {poolSummary.pending_review_count} · Open investigations: {poolSummary.open_investigations} · Pending appeals: {poolSummary.pending_appeals} · Qwen evaluations: {poolSummary.evaluation_count} · Evaluator tokens: {poolSummary.evaluator_tokens}</p>}
                <div className="sub-list" aria-label="Insurance claims and investigations">
                  <div className="sub-item">
                    <div className="card-header"><strong>Claims</strong><span className="badge">{claims.length}</span></div>
                    {claims.length ? claims.map((claim) => (
                      <p className="muted-text" key={String(claim.claim_id)}>
                        <strong>{String(claim.reason || "Claim")}</strong> · {String(claim.status)} · claimant {String(claim.user_id)} · task {String(claim.task_id)} · policy {String(claim.policy_id)} · coverage {String(claim.coverage_limit)} · deductible {String(claim.deductible)} · submitted {String(claim.created_at)}
                        {claim.decision_reason ? ` · ${String(claim.decision_reason)}` : ""}
                        {claim.latest_evaluation ? ` · Qwen: ${String((claim.latest_evaluation as Record<string, unknown>).evaluation_status)} / ${String((claim.latest_evaluation as Record<string, unknown>).recommendation)} · confidence ${String((claim.latest_evaluation as Record<string, unknown>).confidence ?? "n/a")}` : " · Qwen evaluation pending"}
                      </p>
                    )) : <span className="muted-text">No claims recorded.</span>}
                    {claims.map((claim) => claim.latest_evaluation ? (
                      <details key={`evaluation-${String(claim.claim_id)}`}>
                        <summary>Evaluation metadata · {String(claim.claim_id)}</summary>
                        <pre className="muted-text">{JSON.stringify(claim.latest_evaluation, null, 2)}</pre>
                      </details>
                    ) : null)}
                  </div>
                  <div className="sub-item">
                    <div className="card-header"><strong>Investigations &amp; findings</strong><span className="badge">{investigations.length}</span></div>
                    {investigations.length ? investigations.map((investigation) => (
                      <div key={String(investigation.investigation_id)}>
                        <p className="muted-text">Investigation {String(investigation.investigation_id)} · claim {String(investigation.claim_id)} · {String(investigation.status)} · {String(investigation.created_at)}</p>
                        <pre className="muted-text">{JSON.stringify(investigation.findings || [], null, 2)}</pre>
                      </div>
                    )) : <span className="muted-text">No investigations recorded.</span>}
                  </div>
                </div>
                <form className="inline-form" onSubmit={submitClaim}>
                  <input
                    className="field"
                    name="user"
                    placeholder="User ID"
                    defaultValue={activeTask?.user_id || activeProject?.owner_user_id || ""}
                    required
                  />
                  <input
                    className="field"
                    name="task"
                    placeholder="Task ID"
                    defaultValue={activeTask?.task_id || ""}
                    required
                  />
                  <input
                    className="field"
                    name="key"
                    placeholder="Idempotency key"
                    defaultValue={activeTask ? `claim-${activeTask.task_id.slice(0, 8)}` : ""}
                    required
                  />
                  <input
                    className="field"
                    name="evidence"
                    placeholder="64-character Core evidence hash"
                    minLength={64}
                    maxLength={64}
                    required
                  />
                  <input className="field" name="policy" placeholder="Insurance policy ID" required />
                  <input className="field" name="coverage" type="number" min="0.01" step="0.01" placeholder="Coverage limit (credits)" required />
                  <input className="field" name="deductible" type="number" min="0" step="0.01" placeholder="Deductible (credits)" defaultValue="0" required />
                  <select className="field" name="reason" defaultValue="REQUIREMENT_MISSED" aria-label="Claim reason">
                    <option value="REQUIREMENT_MISSED">Requirement missed</option>
                    <option value="INCORRECT_OUTPUT">Incorrect output</option>
                    <option value="INCOMPLETE_OUTPUT">Incomplete output</option>
                    <option value="REGRESSION">Regression</option>
                    <option value="OTHER">Other / unsure</option>
                  </select>
                  <textarea className="field" name="statement" placeholder="Describe what failed and what evidence supports the claim" maxLength={10000} rows={4} required />
                  <textarea className="field" name="response" placeholder="Paste the AI response or relevant output for comparison" maxLength={50000} rows={5} required />
                  <button type="submit" className="btn-primary">
                    Submit simulated claim
                  </button>
                </form>
              </div>

              {claimResult && (
                <div className="drawer-section">
                  <div className="card-header">
                    <h3>Simulated settlement</h3>
                    <span className="badge accent">{claimResult.status}</span>
                  </div>
                  <p className="muted-text">Claim ID: <code>{claimResult.claim_id}</code></p>
                  {claimEvaluation && <p className="muted-text">{claimEvaluation.model} ({claimEvaluation.model_version || "version unavailable"}) assessment: {claimEvaluation.evaluation_status} · {claimEvaluation.recommendation} · confidence {claimEvaluation.confidence ?? "not available"} · evaluator tokens {claimEvaluation.input_tokens ?? "?"}/{claimEvaluation.output_tokens ?? "?"} · {claimEvaluation.latency_ms ?? "?"} ms{claimEvaluation.error_message ? ` · ${claimEvaluation.error_message}` : ""}</p>}
                  {claimEvaluation?.output_json && <details><summary>Evaluation details</summary><pre className="muted-text">{JSON.stringify(claimEvaluation.output_json, null, 2)}</pre></details>}
                  {claimResult.status === "REJECTED" && <form className="inline-form" onSubmit={submitAppeal}>
                    <textarea className="field" name="appeal_statement" placeholder="Explain why this decision should be reviewed" maxLength={10000} rows={3} required />
                    <button type="submit" className="btn-secondary">Submit appeal</button>
                  </form>}
                  {appealStatus && <p className="muted-text">Appeal status: {appealStatus}</p>}
                  <div className="field-row">
                    <button type="button" className="btn-secondary" disabled={claimResult.status !== "APPROVED_PENDING_SETTLEMENT"} onClick={() => void simulateSettlement()}>
                      Calculate and settle verified claim
                    </button>
                  </div>
                </div>
              )}
            </>
          ) : (
            <>
              <div className="drawer-section">
                <h3>Register &amp; authorize workspace</h3>
                <form className="inline-form" onSubmit={submitProject}>
                  <input className="field" name="displayName" placeholder="Owner display name" defaultValue="Local User" required />
                  <input className="field" name="name" placeholder="Project name" required />
                  <input className="field" name="repository" placeholder="Local repository path or public HTTPS Git URL" autoComplete="off" required />
                  <p className="muted-text">Public GitHub, GitLab, and Bitbucket links are checked out for analysis. Private repositories must be available as a local checkout.</p>
                  <label className="checkbox-row">
                    <input name="authorized" type="checkbox" defaultChecked />
                    <span>Authorize workspace access</span>
                  </label>
                  <button type="submit" className="btn-primary" disabled={registering}>
                    {registering ? "Connecting..." : "Connect repository"}
                  </button>
                </form>
              </div>

              <div className="drawer-section">
                <h3>Routing policy</h3>
                <p className="muted-text">
                  Experimental routing parameters remain configurable and are not scientifically validated.
                </p>
                <div className="field-row">
                  <select
                    className="field"
                    aria-label="Routing policy"
                    value={routingPolicy}
                    onChange={(event) => onChangeRoutingConfig(event.target.value as "fixed" | "cost_transfer", executionClass)}
                  >
                    <option value="fixed">fixed</option>
                    <option value="cost_transfer">cost_transfer</option>
                  </select>
                  <select
                    className="field"
                    aria-label="Execution class"
                    value={executionClass}
                    onChange={(event) => onChangeRoutingConfig(routingPolicy, event.target.value as "CENTRAL" | "LOCAL")}
                  >
                    <option value="CENTRAL">CENTRAL</option>
                    <option value="LOCAL">LOCAL</option>
                  </select>
                </div>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => void onDecideRoute(routingPolicy, executionClass)}
                >
                  Test route decision
                </button>
              </div>

              <div className="drawer-section">
                <h3>Environment configuration</h3>
                <p className="muted-text">
                  Configure provider credentials only through host environment variables.
                </p>
                <pre className="code-block">
                  DATABASE_URL{"\n"}
                  SANDBOX_TIMEOUT_SECONDS{"\n"}
                  CORRECTION_BUDGET_TOTAL{"\n"}
                  OPENAI_API_KEY / ANTHROPIC_API_KEY / GEMINI_API_KEY
                </pre>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
