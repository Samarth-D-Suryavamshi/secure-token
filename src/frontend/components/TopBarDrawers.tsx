import { FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { ActiveDrawer, ClaimAppeal, ClaimDetail, ClaimEvaluation, ClaimRecord, InsuranceSeedOut, InvestigationRecord, InsuranceTab, Policy, PoolLedgerEntry, PoolSummaryOut, Project, RoutingDecision, Settlement, Task, WalletOut } from "../types";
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
  poolSummary: PoolSummaryOut | null;
};

const INSURANCE_TABS: { key: InsuranceTab; label: string }[] = [
  { key: "overview", label: "Overview" },
  { key: "claims", label: "Claims" },
  { key: "investigations", label: "Investigations" },
  { key: "appeals", label: "Appeals" },
  { key: "settlements", label: "Settlements" },
];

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
  const [claims, setClaims] = useState<ClaimRecord[]>([]);
  const [investigations, setInvestigations] = useState<InvestigationRecord[]>([]);
  const [claimDetail, setClaimDetail] = useState<ClaimDetail | null>(null);
  const [evaluations, setEvaluations] = useState<ClaimEvaluation[]>([]);
  const [appeals, setAppeals] = useState<ClaimAppeal[]>([]);
  const [modalClaim, setModalClaim] = useState<ClaimDetail | null>(null);
  const [modalEval, setModalEval] = useState<ClaimEvaluation | null>(null);
  const [settlements, setSettlements] = useState<PoolLedgerEntry[]>([]);
  const [wallet, setWallet] = useState<WalletOut | null>(null);
  const [claimEvaluation, setClaimEvaluation] = useState<ClaimEvaluation | null>(null);
  const [appealStatus, setAppealStatus] = useState<string | null>(null);
  const [showClaimForm, setShowClaimForm] = useState(false);
  const [registering, setRegistering] = useState(false);
  const [policies, setPolicies] = useState<Policy[]>([]);
  const [recordsError, setRecordsError] = useState<string | null>(null);
  const [adminToken, setAdminToken] = useState("");
  const [invDecisionReason, setInvDecisionReason] = useState("");
  const [appDecisionReason, setAppDecisionReason] = useState("");
  const [invDecision, setInvDecision] = useState<"APPROVE" | "REJECT" | "REQUEST_EVIDENCE" | "ESCALATE" | "KEEP_OPEN">("APPROVE");
  const [appDecision, setAppDecision] = useState<"APPROVE" | "REJECT" | "KEEP_OPEN">("APPROVE");
  const [insuranceTab, setInsuranceTab] = useState<InsuranceTab>("overview");
  const [evidenceHash, setEvidenceHash] = useState("");
  const [claimReady, setClaimReady] = useState(false);
  const [seeding, setSeeding] = useState(false);

  const statusBadge = (status: string) => {
    const s = status.toUpperCase();
    if (s === "APPROVED" || s === "APPROVED_PENDING_SETTLEMENT" || s === "SETTLED") return "badge ok";
    if (s === "SUBMITTED") return "badge accent";
    if (s === "REJECTED") return "badge err";
    return "badge warn";
  };

  const claimStatusColor = (status: string) => {
    const s = status.toUpperCase();
    if (s === "SETTLED" || s === "APPROVED") return "var(--status-ok)";
    if (s === "SUBMITTED" || s === "APPROVED_PENDING_SETTLEMENT") return "var(--status-accent)";
    if (s === "REJECTED") return "var(--status-err)";
    return "var(--status-warn)";
  };

  const refreshInsuranceRecords = useCallback(async () => {
    setRecordsError(null);
    try {
      const records = await api<{ claims: Array<Record<string, unknown>>; investigations: Array<Record<string, unknown>> }>(
        "/api/insurance/dashboard/records",
      );
      setClaims(records.claims as ClaimRecord[]);
      setInvestigations(records.investigations as InvestigationRecord[]);
    } catch (err) {
      setRecordsError(err instanceof Error ? err.message : "Unable to load insurance records");
      setClaims([]);
      setInvestigations([]);
    }
  }, []);

  const loadPolicies = useCallback(async () => {
    try {
      const ps = await api<Policy[]>("/api/insurance/policies");
      setPolicies(ps);
    } catch {
      setPolicies([{ policy_name: "STANDARD", version_no: 1, config_json: {}, is_simulated: true }]);
    }
  }, []);

  const seedInsurance = async () => {
    setSeeding(true);
    try {
      const seeded = await api<InsuranceSeedOut>("/api/insurance/seed", { method: "POST" });
      setEvidenceHash(seeded.evidence_hash);
      setClaimReady(true);
      await onRefresh();
      await refreshInsuranceRecords();
      await loadPolicies();
      onNotify(`Insurance data seeded. Task ${seeded.task_id.slice(0, 8)}… ready for claims.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Insurance seeding failed", true);
    } finally {
      setSeeding(false);
    }
  };

  const loadWallet = useCallback(async (userId: string) => {
    try {
      const w = await api<WalletOut>(`/api/insurance/wallet/${userId}`);
      setWallet(w);
    } catch {
      setWallet(null);
    }
  }, []);

  const loadClaimDetail = useCallback(async (claimId: string) => {
    try {
      const detail = await api<ClaimDetail>(`/api/claims/${claimId}`);
      setClaimDetail(detail);
      void loadWallet(detail.user_id);
      const [evs, aps] = await Promise.all([
        api<ClaimEvaluation[]>(`/api/claims/${claimId}/evaluations`),
        api<ClaimAppeal[]>(`/api/claims/${claimId}/appeals`),
      ]);
      setEvaluations(evs);
      setAppeals(aps);
      if (evs.length) setClaimEvaluation(evs[evs.length - 1]);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Unable to load claim details", true);
    }
  }, [onNotify, loadWallet]);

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
      const evaluation = await api<ClaimEvaluation>(`/api/claims/${created.claim_id}/evaluate`, { method: "POST" });
      setClaimEvaluation(evaluation);
      setAppealStatus(null);
      await onRefresh();
      await refreshInsuranceRecords();
      await loadClaimDetail(created.claim_id);
      onNotify(`Claim evaluated and recorded (${created.status})`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Claim submission failed", true);
    }
  };

  const evaluateClaim = async (claimId: string) => {
    try {
      const evaluation = await api<ClaimEvaluation>(`/api/claims/${claimId}/evaluate`, { method: "POST" });
      setClaimEvaluation(evaluation);
      await loadClaimDetail(claimId);
      await refreshInsuranceRecords();
      onNotify("Claim re-evaluated");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Claim evaluation failed", true);
    }
  };

  const simulateSettlement = async (claimId: string, amount?: string) => {
    try {
      const settled = await api<Settlement>(`/api/claims/${claimId}/simulate-settlement`, {
        method: "POST",
        body: JSON.stringify(amount ? { amount } : undefined),
      });
      await loadClaimDetail(claimId);
      await refreshInsuranceRecords();
      await loadSettlementLedger();
      onNotify(`Settlement simulated: ${settled.amount} credits (${settled.status})`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Simulated settlement failed", true);
    }
  };

  const submitAppeal = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!claimDetail) return;
    const form = new FormData(event.currentTarget);
    try {
      const appeal = await api<{ status: string; appeal_id: string }>(`/api/claims/${claimDetail.claim_id}/appeals`, {
        method: "POST",
        body: JSON.stringify({
          user_id: claimDetail.user_id,
          idempotency_key: `appeal-${claimDetail.claim_id.slice(0, 24)}`,
          statement: form.get("appeal_statement"),
          evidence_refs: [],
        }),
      });
      setAppealStatus(appeal.status);
      await loadClaimDetail(claimDetail.claim_id);
      await onRefresh();
      onNotify("Appeal submitted for review");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Appeal submission failed", true);
    }
  };

  const openInvestigation = async (claimId: string) => {
    try {
      await api<{ investigation_id: string; status: string }>(`/api/claims/${claimId}/investigations`, {
        method: "POST",
      });
      await refreshInsuranceRecords();
      await loadClaimDetail(claimId);
      onNotify("Investigation opened");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Unable to open investigation", true);
    }
  };

  const decideInvestigation = async (investigationId: string, decision: string) => {
    if (!adminToken) {
      onNotify("Enter the insurance administrator token to manage investigations", true);
      return;
    }
    try {
      await api<{ status: string; claim_id: string; reason: string }>(
        `/api/insurance/investigations/${investigationId}/decision`,
        {
          method: "POST",
          headers: { "X-Insurance-Admin-Token": adminToken },
          body: JSON.stringify({ decision, reason: invDecisionReason }),
        },
      );
      await refreshInsuranceRecords();
      if (claimDetail) await loadClaimDetail(claimDetail.claim_id);
      setInvDecisionReason("");
      onNotify(`Investigation ${decision.toLowerCase()}`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Investigation decision failed", true);
    }
  };

  const decideAppeal = async (appealId: string, decision: string) => {
    if (!adminToken) {
      onNotify("Enter the insurance administrator token to manage appeals", true);
      return;
    }
    try {
      await api<{ status: string; claim_id: string; claim_status: string; reason: string }>(
        `/api/insurance/appeals/${appealId}/decision`,
        {
          method: "POST",
          headers: { "X-Insurance-Admin-Token": adminToken },
          body: JSON.stringify({ decision, reason: appDecisionReason }),
        },
      );
      await refreshInsuranceRecords();
      if (claimDetail) await loadClaimDetail(claimDetail.claim_id);
      setAppDecisionReason("");
      setAppealStatus(decision);
      onNotify(`Appeal ${decision.toLowerCase()}`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Appeal decision failed", true);
    }
  };

  const loadSettlementLedger = useCallback(async () => {
    try {
      const ledger = await api<PoolLedgerEntry[]>("/api/insurance/settlements/ledger");
      setSettlements(ledger);
    } catch {
      setSettlements([]);
    }
  }, []);

  useEffect(() => {
    if (drawer !== "claim") return;
    const timer = window.setTimeout(() => {
      void refreshInsuranceRecords();
      void loadPolicies();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [drawer, poolSummary?.claims_count, poolSummary?.open_investigations, refreshInsuranceRecords, loadPolicies]);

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

  const renderClaimsList = () => (
    <div className="sub-list" aria-label="Insurance claims">
      {claims.map((claim) => (
        <div
          key={claim.claim_id}
          className="sub-item"
          onClick={async () => {
            setModalClaim(null);
            setModalEval(null);
            const detail = await api<ClaimDetail>(`/api/claims/${claim.claim_id}`);
            setModalClaim(detail);
            const evs = await api<ClaimEvaluation[]>(`/api/claims/${claim.claim_id}/evaluations`);
            if (evs.length) setModalEval(evs[evs.length - 1]);
          }}
          style={{ cursor: "pointer", borderLeft: `3px solid ${claimStatusColor(claim.status)}` }}
        >
          <div className="card-header">
            <span>{claim.claim_id.slice(0, 12)}…</span>
            <span className={statusBadge(claim.status)} style={{ color: claimStatusColor(claim.status) }}>
              {claim.status}
            </span>
          </div>
          <p className="muted-text">
            {claim.reason} · task {claim.task_id.slice(0, 8)}… · policy {claim.policy_id}
            · coverage {claim.coverage_limit} · deductible {claim.deductible}
            · submitted {new Date(claim.created_at).toLocaleDateString()}
          </p>
          {claim.decision_reason && <p className="muted-text">Decision: {claim.decision_reason}</p>}
          {claim.latest_evaluation && (
            <p className="muted-text">
              Qwen: {claim.latest_evaluation.evaluation_status} · {claim.latest_evaluation.recommendation}
              · confidence {claim.latest_evaluation.confidence ?? "n/a"}
            </p>
          )}
        </div>
      ))}
    </div>
  );

  const renderClaimDetail = () => {
    if (!claimDetail) return null;
    const latestEval = claimEvaluation || evaluations[evaluations.length - 1];
    return (
      <div className="drawer-section">
        <div className="card-header">
          <h3>Claim detail</h3>
          <span className={statusBadge(claimDetail.status)} style={{ color: claimStatusColor(claimDetail.status) }}>
            {claimDetail.status}
          </span>
        </div>
        <div className="field-row">
          <div className="sub-item">
            <strong>{claimDetail.claim_id.slice(0, 12)}…</strong>
            <p className="muted-text">Claim ID</p>
          </div>
          <div className="sub-item">
            <strong>{claimDetail.task_id.slice(0, 8)}…</strong>
            <p className="muted-text">Task ID</p>
          </div>
          <div className="sub-item">
            <strong>{claimDetail.policy_id}</strong>
            <p className="muted-text">Policy</p>
          </div>
          <div className="sub-item">
            <strong>{claimDetail.coverage_limit}</strong>
            <p className="muted-text">Coverage (credits)</p>
          </div>
          <div className="sub-item">
            <strong>{claimDetail.deductible}</strong>
            <p className="muted-text">Deductible (credits)</p>
          </div>
          <div className="sub-item">
            <strong>{claimDetail.reason}</strong>
            <p className="muted-text">Reason</p>
          </div>
        </div>
        <p className="muted-text"><strong>Claimant statement:</strong> {claimDetail.claimant_statement}</p>
        <p className="muted-text"><strong>Response text:</strong> {claimDetail.response_text}</p>
        <p className="muted-text"><strong>Evidence hash:</strong> {claimDetail.evidence_hash}</p>
        {claimDetail.decision_reason && <p className="muted-text"><strong>Decision:</strong> {claimDetail.decision_reason}</p>}

        {latestEval && (
          <div className="sub-item">
            <div className="card-header"><strong>Qwen evaluation</strong></div>
            <p className="muted-text">
              {latestEval.evaluation_status} · {latestEval.recommendation}
              · confidence {latestEval.confidence ?? "n/a"}
              · {latestEval.model} ({latestEval.model_version || "n/a"})
              · {latestEval.latency_ms ?? "?"} ms
            </p>
            {latestEval.error_message && <p className="muted-text" style={{ color: "var(--status-err)" }}>Error: {latestEval.error_message}</p>}
          </div>
        )}

        <div className="field-row">
          {(claimDetail.status === "SUBMITTED" || claimDetail.status === "MANUAL_REVIEW") && (
            <>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void evaluateClaim(claimDetail.claim_id)}
              >
                Analyse claim (Qwen evaluation)
              </button>
              {claimDetail.status === "MANUAL_REVIEW" && (
                <button type="button" className="btn-secondary" onClick={() => void openInvestigation(claimDetail.claim_id)}>
                  Open investigation
                </button>
              )}
            </>
          )}
          {claimDetail.status === "APPROVED_PENDING_SETTLEMENT" && (
            <button type="button" className="btn-primary" onClick={() => void simulateSettlement(claimDetail.claim_id)}>
              Calculate and settle verified claim
            </button>
          )}
          {claimDetail.status === "REJECTED" && (
            <button type="button" className="btn-secondary" onClick={() => setShowClaimForm((p) => !p)}>
              Submit appeal
            </button>
          )}
        </div>

        {claimDetail.status === "REJECTED" && showClaimForm && (
          <form className="inline-form" onSubmit={submitAppeal}>
            <textarea className="field" name="appeal_statement" placeholder="Explain why this decision should be reviewed" maxLength={10000} rows={3} required />
            <button type="submit" className="btn-secondary">Submit appeal</button>
          </form>
        )}
        {appealStatus && <p className="muted-text">Appeal status: {appealStatus}</p>}
      </div>
    );
  };

  const renderClaimModal = () => {
    if (!modalClaim) return null;
    const latestEval = modalEval || evaluations[evaluations.length - 1];
    return (
      <>
        <div className="drawer-backdrop" onClick={() => setModalClaim(null)} role="dialog" aria-modal="true" style={{ zIndex: 50 }}>
          <div className="drawer-panel" style={{ width: "min(720px, 92vw)", maxHeight: "90vh", overflowY: "auto", zIndex: 51 }} onClick={(event) => event.stopPropagation()}>
            <div className="drawer-header" style={{ position: "sticky", top: 0, background: "inherit" }}>
              <h2>
                <InsuranceShieldIcon />
                <span>Claim details</span>
              </h2>
              <button type="button" className="icon-btn" onClick={() => setModalClaim(null)} aria-label="Close claim details">
                <CloseIcon />
              </button>
            </div>
            <div className="drawer-body">
              <div className="drawer-section">
                <div className="card-header">
                  <h3>Claim overview</h3>
                  <span className={statusBadge(modalClaim.status)} style={{ color: claimStatusColor(modalClaim.status) }}>
                    {modalClaim.status}
                  </span>
                </div>
                <div className="field-row">
                  <div className="sub-item">
                    <strong>{modalClaim.claim_id}</strong>
                    <p className="muted-text">Claim ID</p>
                  </div>
                  <div className="sub-item">
                    <strong>{modalClaim.task_id}</strong>
                    <p className="muted-text">Task ID</p>
                  </div>
                  <div className="sub-item">
                    <strong>{modalClaim.user_id}</strong>
                    <p className="muted-text">Claimant user ID</p>
                  </div>
                  <div className="sub-item">
                    <strong>{modalClaim.policy_id}</strong>
                    <p className="muted-text">Policy</p>
                  </div>
                  <div className="sub-item">
                    <strong>{modalClaim.coverage_limit}</strong>
                    <p className="muted-text">Coverage limit (credits)</p>
                  </div>
                  <div className="sub-item">
                    <strong>{modalClaim.deductible}</strong>
                    <p className="muted-text">Deductible (credits)</p>
                  </div>
                  <div className="sub-item">
                    <strong>{modalClaim.reason}</strong>
                    <p className="muted-text">Reason</p>
                  </div>
                  <div className="sub-item">
                    <strong>{new Date(modalClaim.created_at).toLocaleString()}</strong>
                    <p className="muted-text">Submitted at</p>
                  </div>
                </div>
                {modalClaim.decision_reason && (
                  <p className="muted-text"><strong>Decision:</strong> {modalClaim.decision_reason}</p>
                )}
                <p className="muted-text"><strong>Evidence hash:</strong> {modalClaim.evidence_hash}</p>
              </div>

              <div className="drawer-section">
                <div className="card-header">
                  <h3>Claimant statement</h3>
                </div>
                <p className="muted-text">{modalClaim.claimant_statement}</p>
              </div>

              <div className="drawer-section">
                <div className="card-header">
                  <h3>Response text</h3>
                </div>
                <p className="muted-text">{modalClaim.response_text}</p>
              </div>

              {latestEval && (
                <div className="drawer-section">
                  <div className="card-header">
                    <h3>Qwen evaluation</h3>
                  </div>
                  <p className="muted-text">
                    {latestEval.evaluation_status} · {latestEval.recommendation}
                    · confidence {latestEval.confidence ?? "n/a"}
                    · {latestEval.model} ({latestEval.model_version || "n/a"})
                    · {latestEval.latency_ms ?? "?"} ms
                  </p>
                  {latestEval.error_message && <p className="muted-text" style={{ color: "var(--status-err)" }}>Error: {latestEval.error_message}</p>}
                </div>
              )}

              <div className="drawer-section">
                <div className="card-header"><h3>Actions</h3></div>
                <div className="field-row" style={{ flexWrap: "wrap", gap: "8px" }}>
                  {(modalClaim.status === "SUBMITTED" || modalClaim.status === "MANUAL_REVIEW") && (
                    <>
                      <button
                        type="button"
                        className="btn-primary"
                        disabled={modalClaim.status !== "SUBMITTED" && modalClaim.status !== "MANUAL_REVIEW"}
                        onClick={() => {
                          setModalClaim(null);
                          void evaluateClaim(modalClaim.claim_id);
                        }}
                      >
                        Analyse claim (Qwen evaluation)
                      </button>
                      {modalClaim.status === "MANUAL_REVIEW" && (
                        <button type="button" className="btn-secondary" onClick={() => {
                          setModalClaim(null);
                          void openInvestigation(modalClaim.claim_id);
                        }}>
                          Open investigation
                        </button>
                      )}
                    </>
                  )}
                  {modalClaim.status === "APPROVED_PENDING_SETTLEMENT" && (
                    <button type="button" className="btn-primary" onClick={() => {
                      setModalClaim(null);
                      void simulateSettlement(modalClaim.claim_id);
                    }}>
                      Calculate and settle verified claim
                    </button>
                  )}
                  {modalClaim.status === "REJECTED" && (
                    <button type="button" className="btn-secondary" onClick={() => {
                      setModalClaim(null);
                      setShowClaimForm(true);
                    }}>
                      Submit appeal
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      </>
    );
  };

  if (drawer === "none") return null;

  return (
    <div className="drawer-backdrop" onClick={onClose} role="dialog" aria-modal="true">
      <div className="drawer-panel" onClick={(event) => event.stopPropagation()}>
        <div className="drawer-header">
          <h2>
            {drawer === "claim" ? (
              <>
                <InsuranceShieldIcon />
                <span>Insurance Workflow Dashboard</span>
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
              <div className="field-row" style={{ gap: "8px", marginBottom: "12px" }}>
                {INSURANCE_TABS.map((tab) => (
                  <button
                    key={tab.key}
                    type="button"
                    className={`field ${insuranceTab === tab.key ? "btn-primary" : "btn-secondary"}`}
                    onClick={() => setInsuranceTab(tab.key)}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              {insuranceTab === "overview" && (
                <>
                  <div className="drawer-section">
                    <div className="card-header">
                      <h3>Pool overview</h3>
                      <span className="badge accent">Simulated Pool</span>
                    </div>
                    {recordsError && <p className="muted-text" style={{ color: "var(--status-err)" }}>Unable to load claims: {recordsError}</p>}
                    {poolSummary && (
                      <div className="field-row">
                        <div className="sub-item">
                          <strong>{poolSummary.funded}</strong>
                          <p className="muted-text">Pool funded (credits)</p>
                        </div>
                        <div className="sub-item">
                          <strong>{poolSummary.available}</strong>
                          <p className="muted-text">Available (credits)</p>
                        </div>
                        <div className="sub-item">
                          <strong>{poolSummary.paid}</strong>
                          <p className="muted-text">Paid claims (credits)</p>
                        </div>
                        <div className="sub-item">
                          <strong>{poolSummary.payout_count}</strong>
                          <p className="muted-text">Payouts</p>
                        </div>
                        <div className="sub-item">
                          <strong>{poolSummary.claims_count}</strong>
                          <p className="muted-text">Total claims</p>
                        </div>
                        <div className="sub-item">
                          <strong>{poolSummary.pending_review_count}</strong>
                          <p className="muted-text">Needs review</p>
                        </div>
                        <div className="sub-item">
                          <strong>{poolSummary.open_investigations}</strong>
                          <p className="muted-text">Open investigations</p>
                        </div>
                        <div className="sub-item">
                          <strong>{poolSummary.pending_appeals}</strong>
                          <p className="muted-text">Pending appeals</p>
                        </div>
                        <div className="sub-item">
                          <strong>{poolSummary.evaluation_count}</strong>
                          <p className="muted-text">Qwen evaluations</p>
                        </div>
                        <div className="sub-item">
                          <strong>{poolSummary.evaluator_tokens}</strong>
                          <p className="muted-text">Evaluator tokens</p>
                        </div>
                      </div>
                    )}
                    {!poolSummary && <span className="muted-text">Pool not initialised.</span>}
                  </div>

                  <div className="drawer-section">
                    <div className="card-header">
                      <h3>Recent claims ({claims.length})</h3>
                    </div>
                    {claims.length ? renderClaimsList() : <span className="muted-text">No claims recorded.</span>}
                  </div>

                  <div className="drawer-section">
                    <div className="card-header">
                      <h3>Raise a simulated claim</h3>
                      <span className={claimReady ? "badge ok" : "badge warn"}>
                        {claimReady ? "Claim ready — evidence hash pre-filled" : "Seed insurance data first"}
                      </span>
                    </div>
                    <p className="muted-text">
                      Read-only Core evidence boundary. Requires the 64-character Core evidence SHA-256 hash and cannot settle real funds or mutate Core task outcomes.
                    </p>
                    {!claimReady && (
                      <div className="field-row" style={{ gap: "8px", marginBottom: "12px" }}>
                        <button
                          type="button"
                          className="btn-primary"
                          disabled={seeding}
                          onClick={seedInsurance}
                        >
                          {seeding ? "Seeding insurance data…" : "Seed insurance data (user, project, task, R2 review, PRE snapshot, pool)"}
                        </button>
                      </div>
                    )}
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
                        value={evidenceHash}
                        onChange={(e) => setEvidenceHash(e.target.value)}
                        required
                        disabled={!claimReady}
                      />
                      {claimReady && <p className="muted-text" style={{ fontSize: "0.85rem", color: "var(--status-ok)" }}>
                        Evidence hash pre-filled from seeded task ({evidenceHash.slice(0, 16)}…)
                      </p>}
                      <select
                        className="field"
                        name="policy"
                        required
                        defaultValue={policies.length ? policies[0].policy_name : "STANDARD"}
                      >
                        {policies.map((p) => (
                          <option key={`${p.policy_name}-${p.version_no}`} value={p.policy_name}>
                            {p.policy_name} (v{p.version_no})
                          </option>
                        ))}
                      </select>
                      <p className="muted-text">
                        Simulated policy name (e.g., STANDARD). Configured server-side; DB credentials are never shown on the UI.
                      </p>
                      <input className="field" name="coverage" type="number" min="0.01" step="0.01" placeholder="Coverage limit (credits)" required />
                      <input className="field" name="deductible" type="number" min="0" step="0.01" placeholder="Deductible (credits)" defaultValue="0" required />
                      <select className="field" name="reason" defaultValue="REQUIREMENT_MISSED" aria-label="Claim reason">
                        <option value="OBJECTIVE_FAILURE">Objective failure</option>
                        <option value="PARTIAL_FAILURE">Partial failure</option>
                        <option value="SUBJECTIVE_MISMATCH">Subjective mismatch</option>
                        <option value="NO_FAILURE">No failure</option>
                        <option value="UNCLEAR">Unclear</option>
                        <option value="REQUIREMENT_MISSED">Requirement missed</option>
                        <option value="INCORRECT_OUTPUT">Incorrect output</option>
                        <option value="INCOMPLETE_OUTPUT">Incomplete output</option>
                        <option value="REGRESSION">Regression</option>
                        <option value="OTHER">Other / unsure</option>
                      </select>
                      <textarea className="field" name="statement" placeholder="Describe what failed and what evidence supports the claim" maxLength={10000} rows={4} required />
                      <textarea className="field" name="response" placeholder="Paste the AI response or relevant output for comparison" maxLength={50000} rows={5} required />
                      <button type="submit" className="btn-primary" disabled={!claimReady}>
                        {claimReady ? "Raise simulated claim" : "Seed data first"}
                      </button>
                    </form>
                  </div>

                  <div className="field-row">
                    <button type="button" className="btn-secondary" onClick={() => setShowClaimForm((p) => !p)}>
                      {showClaimForm ? "Hide claim form" : "Raise a claim"}
                    </button>
                  </div>
                </>
              )}

              {insuranceTab === "claims" && (
                <>
                  <div className="drawer-section">
                    <div className="card-header">
                      <h3>All claims ({claims.length})</h3>
                    </div>
                    {claims.length ? renderClaimsList() : <span className="muted-text">No claims recorded.</span>}
                  </div>
                  {claimDetail && renderClaimDetail()}
                </>
              )}

              {insuranceTab === "investigations" && (
                <>
                  <div className="drawer-section">
                    <div className="card-header">
                      <h3>Investigations ({investigations.length})</h3>
                    </div>
                    {investigations.length ? (
                      <div className="sub-list" aria-label="Insurance investigations">
                        {investigations.map((investigation) => (
                          <div key={investigation.investigation_id} className="sub-item">
                            <div className="card-header">
                              <span>Investigation {investigation.investigation_id.slice(0, 12)}…</span>
                              <span className="badge accent">{investigation.status}</span>
                            </div>
                            <p className="muted-text">
                              Claim {investigation.claim_id.slice(0, 8)}… · {investigation.status}
                              · {new Date(investigation.created_at).toLocaleDateString()}
                            </p>
                            {investigation.findings.length ? (
                              <details>
                                <summary>Findings</summary>
                                <pre className="muted-text">{JSON.stringify(investigation.findings, null, 2)}</pre>
                              </details>
                            ) : <span className="muted-text">No findings recorded.</span>}
                            <div className="field-row" style={{ marginTop: "8px", gap: "8px", flexWrap: "wrap" }}>
                              <input
                                className="field"
                                placeholder="Decision reason"
                                value={invDecisionReason}
                                onChange={(e) => setInvDecisionReason(e.target.value)}
                              />
                              <select
                                className="field"
                                value={invDecision}
                                onChange={(e) => setInvDecision(e.target.value as "APPROVE" | "REJECT" | "REQUEST_EVIDENCE" | "ESCALATE" | "KEEP_OPEN")}
                              >
                                <option value="APPROVE">Approve</option>
                                <option value="REJECT">Reject</option>
                                <option value="REQUEST_EVIDENCE">Request evidence</option>
                                <option value="ESCALATE">Escalate</option>
                                <option value="KEEP_OPEN">Keep open</option>
                              </select>
                              <input
                                className="field"
                                placeholder="Admin token"
                                value={adminToken}
                                onChange={(e) => setAdminToken(e.target.value)}
                              />
                              <button type="button" className="btn-secondary" onClick={() => void decideInvestigation(investigation.investigation_id, invDecision)}>
                                Decide
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : <span className="muted-text">No investigations recorded.</span>}
                  </div>
                </>
              )}

              {insuranceTab === "appeals" && (
                <>
                  <div className="drawer-section">
                    <div className="card-header">
                      <h3>Appeals ({appeals.length})</h3>
                    </div>
                    {appeals.length ? (
                      <div className="sub-list" aria-label="Insurance appeals">
                        {appeals.map((appeal) => (
                          <div key={appeal.appeal_id} className="sub-item">
                            <div className="card-header">
                              <span>Appeal {appeal.appeal_id.slice(0, 12)}…</span>
                              <span className={statusBadge(appeal.status)}>{appeal.status}</span>
                            </div>
                            <p className="muted-text">
                              Claim {appeal.claim_id.slice(0, 8)}… · {appeal.status}
                              · {appeal.decision_reason ? `Decision: ${appeal.decision_reason}` : "Pending"}
                              · {new Date(appeal.created_at).toLocaleDateString()}
                            </p>
                            <p className="muted-text"><strong>Statement:</strong> {appeal.statement}</p>
                            <div className="field-row" style={{ marginTop: "8px", gap: "8px", flexWrap: "wrap" }}>
                              <input
                                className="field"
                                placeholder="Decision reason"
                                value={appDecisionReason}
                                onChange={(e) => setAppDecisionReason(e.target.value)}
                              />
                              <select
                                className="field"
                                value={appDecision}
                                onChange={(e) => setAppDecision(e.target.value as "APPROVE" | "REJECT" | "KEEP_OPEN")}
                              >
                                <option value="APPROVE">Approve</option>
                                <option value="REJECT">Reject</option>
                                <option value="KEEP_OPEN">Keep open</option>
                              </select>
                              <input
                                className="field"
                                placeholder="Admin token"
                                value={adminToken}
                                onChange={(e) => setAdminToken(e.target.value)}
                              />
                              <button type="button" className="btn-secondary" onClick={() => void decideAppeal(appeal.appeal_id, appDecision)}>
                                Decide
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : <span className="muted-text">No appeals recorded.</span>}
                  </div>
                </>
              )}

              {insuranceTab === "settlements" && (
                <>
                  <div className="drawer-section">
                    <div className="card-header">
                      <h3>Settlement ledger ({settlements.length})</h3>
                    </div>
                    {settlements.length ? (
                      <div className="sub-list" aria-label="Settlement ledger">
                        {settlements.map((entry) => (
                          <div key={entry.entry_id} className="sub-item">
                            <div className="card-header">
                              <span>{entry.entry_type}</span>
                              <span className="badge accent">{entry.amount}</span>
                            </div>
                            <p className="muted-text">
                              Claim {entry.claim_id ? entry.claim_id.slice(0, 8) + "…" : "—"}
                              · {new Date(entry.occurred_at).toLocaleDateString()}
                            </p>
                          </div>
                        ))}
                      </div>
                    ) : <span className="muted-text">No settlement ledger entries.</span>}
                  </div>
                  <div className="drawer-section">
                    <div className="card-header"><h3>Wallet</h3></div>
                    {wallet ? (
                      <div className="field-row">
                        <div className="sub-item">
                          <strong>{wallet.balance}</strong>
                          <p className="muted-text">Wallet balance (credits)</p>
                        </div>
                        <div className="sub-item">
                          <strong>{wallet.entries.length}</strong>
                          <p className="muted-text">Ledger entries</p>
                        </div>
                      </div>
                    ) : <span className="muted-text">Wallet not initialised.</span>}
                  </div>
                  {claimDetail && (
                    <div className="drawer-section">
                      <div className="card-header"><h3>Settle claim</h3></div>
                      <p className="muted-text">
                        Server-calculated payout only; no payout amount is accepted from the client.
                      </p>
                      <button type="button" className="btn-primary" onClick={() => void simulateSettlement(claimDetail.claim_id)}>
                        Simulate settlement
                      </button>
                    </div>
                  )}
                </>
              )}

              {claimDetail && insuranceTab === "claims" && renderClaimDetail()}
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
                <button type="button" className="btn-secondary" onClick={() => void onDecideRoute(routingPolicy, executionClass)}>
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
          {renderClaimModal()}
        </div>
      </div>
    </div>
  );
}
