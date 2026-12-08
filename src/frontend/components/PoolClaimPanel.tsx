import { FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { Project, Task } from "../types";
import { ProjectEntry, Session } from "./AuthGate";
import { statusBadgeClass } from "./poolStatus";

type Integration = {
  integration_id: string;
  provider_name: string;
  provider_org_id: string;
  client_ref: string;
  status: string;
  processing_region: string;
};
type Consent = {
  consent_id: string;
  integration_id: string;
  capacity: "PROJECT_OWNER" | "CLAIMANT";
  purpose: string;
  evidence_categories: string[];
  retention_schedule: string;
  granted_at: string;
  withdrawn_at: string | null;
};
type ProjectedClaim = { claim_ref: string; export_id: string; task_id: string; status: string; state_version: number; updated_at: string };
type SigningKey = { key_id: string; alg: string; public_key: string; issuer: string };
type ExportResult = { export_id: string; status: string; delivery_error: string | null; claim_token: string; provider_org_id: string; expires_at: string };

type PoolClaimPanelProps = {
  session: Session;
  activeProject: Project | null;
  activeTask: Task | null;
  onNotify: (msg: string, isError?: boolean) => void;
};

/** Core side of the simulated Pool (child 16): connect, consent, export, then follow status. */
export function PoolClaimPanel({ session, activeProject, activeTask, onNotify }: PoolClaimPanelProps) {
  const projectId = activeProject?.project_id ?? null;
  const membership: ProjectEntry | undefined = session.projects.find((p) => p.project_id === projectId);
  const role = membership?.role ?? null;
  const isOwner = role === "OWNER";
  const isTaskUser = !!activeTask && activeTask.user_id === session.account.user_id;

  const [integrations, setIntegrations] = useState<Integration[]>([]);
  const [selectedIntegration, setSelectedIntegration] = useState("");
  const [consents, setConsents] = useState<Consent[]>([]);
  const [claims, setClaims] = useState<ProjectedClaim[]>([]);
  const [signingKey, setSigningKey] = useState<SigningKey | null>(null);
  const [lastExport, setLastExport] = useState<ExportResult | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!projectId) return;
    try {
      const [list, projected] = await Promise.all([
        api<Integration[]>(`/api/v1/projects/${projectId}/pool-integrations`),
        api<ProjectedClaim[]>(`/api/v1/projects/${projectId}/pool-claims`),
      ]);
      setIntegrations(list);
      setClaims(projected);
      setSelectedIntegration((current) => current || list.find((i) => i.status === "ACTIVE")?.integration_id || "");
      if (activeTask) {
        setConsents(await api<Consent[]>(`/api/v1/projects/${projectId}/tasks/${activeTask.task_id}/pool-consents`));
      } else {
        setConsents([]);
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Unable to load Pool status", true);
    }
  }, [projectId, activeTask, onNotify]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const showSigningKey = async () => {
    try {
      setSigningKey(await api<SigningKey>("/api/v1/pool/core-signing-key"));
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Unable to read the Core signing key", true);
    }
  };

  const connect = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!projectId) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    try {
      const created = await api<Integration>(`/api/v1/projects/${projectId}/pool-integrations`, {
        method: "POST",
        body: JSON.stringify({
          provider_org_id: form.get("provider_org_id"),
          provider_integration_id: form.get("provider_integration_id"),
          provider_name: form.get("provider_name"),
          provider_base_url: form.get("provider_base_url"),
          client_ref: form.get("client_ref"),
          callback_key_id: form.get("callback_key_id"),
          callback_public_key: form.get("callback_public_key"),
          service_token: form.get("service_token"),
          simulation_acknowledged: form.get("ack") === "on",
        }),
      });
      event.currentTarget.reset();
      onNotify(`Provider connection ${created.status === "ACTIVE" ? "active" : "pending provider confirmation"}`);
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Provider connection failed", true);
    } finally {
      setBusy(false);
    }
  };

  const grant = async (capacity: "PROJECT_OWNER" | "CLAIMANT") => {
    if (!projectId || !activeTask || !selectedIntegration) return;
    try {
      await api(`/api/v1/projects/${projectId}/tasks/${activeTask.task_id}/pool-consents`, {
        method: "POST",
        body: JSON.stringify({ integration_id: selectedIntegration, capacity }),
      });
      onNotify(capacity === "PROJECT_OWNER" ? "Owner consent recorded" : "Claimant consent recorded");
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Consent failed", true);
    }
  };

  const withdraw = async (consentId: string) => {
    if (!projectId) return;
    try {
      const result = await api<{ revoked_exports: string[] }>(
        `/api/v1/projects/${projectId}/pool-consents/${consentId}/withdraw`, { method: "POST" });
      onNotify(`Consent withdrawn; ${result.revoked_exports.length} export(s) revoked`);
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Withdrawal failed", true);
    }
  };

  const exportEvidence = async () => {
    if (!projectId || !activeTask || !selectedIntegration) return;
    setBusy(true);
    try {
      const result = await api<ExportResult>(`/api/v1/projects/${projectId}/tasks/${activeTask.task_id}/pool-exports`, {
        method: "POST",
        body: JSON.stringify({ integration_id: selectedIntegration }),
      });
      setLastExport(result);
      onNotify(result.status === "DELIVERED" ? "Signed evidence export delivered" : `Export signed; delivery: ${result.delivery_error}`,
               result.status !== "DELIVERED");
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Export failed", true);
    } finally {
      setBusy(false);
    }
  };

  if (!projectId) {
    return (
      <div className="drawer-section">
        <h3>Select a project</h3>
        <p className="muted-text">Choose a workspace project to manage simulated Pool claims.</p>
      </div>
    );
  }

  const activeConsents = consents.filter((c) => !c.withdrawn_at && c.integration_id === selectedIntegration);
  const hasOwnerConsent = activeConsents.some((c) => c.capacity === "PROJECT_OWNER");
  const hasClaimantConsent = activeConsents.some((c) => c.capacity === "CLAIMANT");

  return (
    <>
      <div className="drawer-section">
        <div className="card-header">
          <h3>Simulated Insurance Pool</h3>
          <span className="badge warn">SIMULATION ONLY</span>
        </div>
        <p className="muted-text">
          Claims are adjudicated by an external simulated provider. Credits are simulated and non-transferable:
          no real money, insurance, payment or legal process is involved, and Pool decisions never change task outcomes.
        </p>
      </div>

      <div className="drawer-section">
        <div className="card-header">
          <h3>Provider connections</h3>
          <span className="badge">{role ?? "NO ACCESS"}</span>
        </div>
        {integrations.length === 0 ? (
          <p className="muted-text">No provider is connected to this project.</p>
        ) : (
          <div className="sub-list">
            {integrations.map((integration) => (
              <label key={integration.integration_id} className="sub-item checkbox-row">
                <input type="radio" name="integration" checked={selectedIntegration === integration.integration_id}
                       onChange={() => setSelectedIntegration(integration.integration_id)}
                       disabled={integration.status !== "ACTIVE"} />
                <span>{integration.provider_name} · {integration.client_ref} · {integration.processing_region}</span>
                <span className={statusBadgeClass(integration.status)}>{integration.status}</span>
              </label>
            ))}
          </div>
        )}
        {isOwner && (
          <details>
            <summary className="muted-text">Connect a simulated provider</summary>
            <div className="btn-row">
              <button type="button" className="btn-secondary" onClick={() => void showSigningKey()}>
                Show Core export key for the provider
              </button>
            </div>
            {signingKey && (
              <pre className="code-block">{`issuer: ${signingKey.issuer}\nkey_id: ${signingKey.key_id}\nalg: ${signingKey.alg}\npublic_key: ${signingKey.public_key}`}</pre>
            )}
            <form className="inline-form" onSubmit={connect}>
              <div className="field-row">
                <input className="field" name="provider_name" placeholder="Provider name" required />
                <input className="field" name="provider_base_url" placeholder="Provider base URL" required />
              </div>
              <div className="field-row">
                <input className="field" name="provider_org_id" placeholder="Provider org id" required />
                <input className="field" name="provider_integration_id" placeholder="Provider integration id" required />
              </div>
              <div className="field-row">
                <input className="field" name="client_ref" placeholder="Client reference" required />
                <input className="field" name="callback_key_id" placeholder="Callback key id" required />
              </div>
              <input className="field" name="callback_public_key" placeholder="Callback public key (base64)" required />
              <input className="field" name="service_token" type="password" placeholder="Integration service token"
                     autoComplete="off" required />
              <label className="checkbox-row">
                <input name="ack" type="checkbox" required />
                <span>I understand this is an internal simulation with simulated credits only</span>
              </label>
              <button type="submit" className="btn-primary" disabled={busy}>Connect provider</button>
            </form>
          </details>
        )}
      </div>

      <div className="drawer-section">
        <h3>Claim for the selected task</h3>
        {!activeTask ? (
          <p className="muted-text">Select a completed task to export evidence for a claim.</p>
        ) : !selectedIntegration ? (
          <p className="muted-text">An active provider connection is required.</p>
        ) : (
          <>
            <p className="muted-text">
              Export shares hashes, statuses, acceptance results and usage counts only — never source code, prompts or secrets.
              Both the project owner and the task&apos;s own user must consent.
            </p>
            <div className="btn-row">
              <span className={hasOwnerConsent ? "badge ok" : "badge warn"}>Owner consent {hasOwnerConsent ? "granted" : "missing"}</span>
              <span className={hasClaimantConsent ? "badge ok" : "badge warn"}>Claimant consent {hasClaimantConsent ? "granted" : "missing"}</span>
            </div>
            <div className="btn-row">
              {isOwner && !hasOwnerConsent && (
                <button type="button" className="btn-secondary" onClick={() => void grant("PROJECT_OWNER")}>Grant owner consent</button>
              )}
              {isTaskUser && !hasClaimantConsent && (
                <button type="button" className="btn-secondary" onClick={() => void grant("CLAIMANT")}>Grant claimant consent</button>
              )}
              {isTaskUser && (
                <button type="button" className="btn-primary" disabled={busy || !hasOwnerConsent || !hasClaimantConsent}
                        onClick={() => void exportEvidence()}>
                  {busy ? "Signing..." : "Sign & send evidence export"}
                </button>
              )}
            </div>
            {activeConsents.length > 0 && (
              <div className="sub-list">
                {activeConsents.map((consent) => (
                  <div key={consent.consent_id} className="sub-item">
                    <div className="card-header">
                      <span>{consent.capacity} · {consent.purpose}</span>
                      <button type="button" className="btn-danger" onClick={() => void withdraw(consent.consent_id)}>Withdraw</button>
                    </div>
                    <p className="muted-text">{consent.evidence_categories.join(", ")} · retention {consent.retention_schedule}</p>
                  </div>
                ))}
              </div>
            )}
            {lastExport && (
              <div className="sub-item">
                <div className="card-header">
                  <span>Export {lastExport.export_id.slice(0, 8)}…</span>
                  <span className={statusBadgeClass(lastExport.status)}>{lastExport.status}</span>
                </div>
                <p className="muted-text">
                  One-time claim token — shown once. Use it in the provider portal to file the claim before {new Date(lastExport.expires_at).toLocaleString()}.
                </p>
                <pre className="code-block">{lastExport.claim_token}</pre>
              </div>
            )}
          </>
        )}
      </div>

      <div className="drawer-section">
        <div className="card-header">
          <h3>Claim status</h3>
          <button type="button" className="btn-secondary" onClick={() => void load()}>Refresh</button>
        </div>
        {claims.length === 0 ? (
          <p className="muted-text">No provider status updates yet.</p>
        ) : (
          <div className="sub-list">
            {claims.map((claim) => (
              <div key={claim.claim_ref} className="sub-item">
                <div className="card-header">
                  <span>Claim {claim.claim_ref.slice(0, 8)}… · task {claim.task_id.slice(0, 8)}…</span>
                  <span className={statusBadgeClass(claim.status)}>{claim.status}</span>
                </div>
                <p className="muted-text">version {claim.state_version} · updated {new Date(claim.updated_at).toLocaleString()}</p>
              </div>
            ))}
          </div>
        )}
      </div>
    </>
  );
}
