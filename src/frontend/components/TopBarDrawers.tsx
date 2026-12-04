import { FormEvent, useState } from "react";
import { api } from "../api";
import { ActiveDrawer, Project, RoutingDecision, Task } from "../types";
import { CloseIcon, InsuranceShieldIcon, SettingsIcon } from "./Icons";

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
}: TopBarDrawersProps) {
  const [claimResult, setClaimResult] = useState<{ claim_id: string; status: string } | null>(null);
  const [settlementAmount, setSettlementAmount] = useState("10.00");
  const [registering, setRegistering] = useState(false);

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
      await api("/api/projects", {
        method: "POST",
        body: JSON.stringify({
          owner_user_id: user.user_id,
          name: form.get("name"),
          repository_path: form.get("path"),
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
          task_id: form.get("task"),
          idempotency_key: form.get("key"),
          evidence_hash: form.get("evidence"),
        }),
      });
      setClaimResult(created);
      onNotify(`Simulated claim submitted (${created.status})`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Claim submission failed", true);
    }
  };

  const simulateSettlement = async () => {
    if (!claimResult) return;
    try {
      const res = await api<{ claim_id: string; status: string; amount: string; simulated: boolean }>(
        `/api/claims/${claimResult.claim_id}/simulate-settlement?amount=${encodeURIComponent(settlementAmount)}`,
        { method: "POST" },
      );
      setClaimResult({ claim_id: res.claim_id, status: res.status });
      onNotify(`Simulated settlement completed: ${res.amount} (${res.status})`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Simulated settlement failed", true);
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
                  <div className="field-row">
                    <input
                      className="field"
                      value={settlementAmount}
                      onChange={(event) => setSettlementAmount(event.target.value)}
                      placeholder="Amount"
                    />
                    <button type="button" className="btn-secondary" onClick={() => void simulateSettlement()}>
                      Simulate settlement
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
                  <input className="field" name="path" placeholder="Absolute repository path" required />
                  <label className="checkbox-row">
                    <input name="authorized" type="checkbox" defaultChecked />
                    <span>Authorize workspace access</span>
                  </label>
                  <button type="submit" className="btn-primary" disabled={registering}>
                    {registering ? "Registering..." : "Register project"}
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
