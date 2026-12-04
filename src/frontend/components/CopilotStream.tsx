import { FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import {
  ClarificationQuestion,
  ContextReconstruction,
  PostSnapshotResult,
  Project,
  ProjectSnapshot,
  RequirementFinding,
  RequirementVersion,
  RoutingDecision,
  Task,
  ToolExecutionResult,
  ToolOperation,
} from "../types";
import { SparkleIcon, TerminalIcon } from "./Icons";

type CopilotStreamProps = {
  activeProject: Project | null;
  activeTask: Task | null;
  chatResponse: { response: string; model: string } | null;
  versions: RequirementVersion[];
  findings: RequirementFinding[];
  questions: ClarificationQuestion[];
  snapshots: ProjectSnapshot[];
  reconstruction: ContextReconstruction | null;
  toolOperations: ToolOperation[];
  routingDecision: RoutingDecision | null;
  showToolRunner: boolean;
  onToggleToolRunner: () => void;
  onPromptSuggestion: (text: string) => void;
  onOpenSettings: () => void;
  onRefreshTaskData: (taskId: string, userId: string) => Promise<void>;
  onRefreshAll: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
};

const TOOL_NAMES = [
  "read_file",
  "list_directory",
  "search_code",
  "create_file",
  "modify_file",
  "apply_patch",
  "inspect_diff",
  "run_command",
  "run_tests",
] as const;

export function CopilotStream({
  activeProject,
  activeTask,
  chatResponse,
  versions,
  findings,
  questions,
  snapshots,
  reconstruction,
  toolOperations,
  routingDecision,
  showToolRunner,
  onToggleToolRunner,
  onPromptSuggestion,
  onOpenSettings,
  onRefreshTaskData,
  onRefreshAll,
  onNotify,
}: CopilotStreamProps) {
  const [postManifest, setPostManifest] = useState<PostSnapshotResult | null>(null);
  const [toolOutput, setToolOutput] = useState<ToolExecutionResult | null>(null);
  const [evalResult, setEvalResult] = useState<{ evaluation_run_id: string; status: string } | null>(null);
  const [answerDrafts, setAnswerDrafts] = useState<Record<string, string>>({});
  const [rejectReason, setRejectReason] = useState("");
  const [showAllDetails, setShowAllDetails] = useState(false);
  const [requirementDocument, setRequirementDocument] = useState("");
  const [loadingRequirementDocument, setLoadingRequirementDocument] = useState(false);

  useEffect(() => {
    if (!activeTask || versions.length) return;
    let cancelled = false;
    setLoadingRequirementDocument(true);
    api<Record<string, unknown>>(`/api/tasks/${activeTask.task_id}/requirements/document`, { method: "POST" })
      .then((document) => { if (!cancelled) setRequirementDocument(JSON.stringify(document, null, 2)); })
      .catch((err) => { if (!cancelled) onNotify(err instanceof Error ? err.message : "Qwen requirement understanding failed", true); })
      .finally(() => { if (!cancelled) setLoadingRequirementDocument(false); });
    return () => { cancelled = true; };
  }, [activeTask?.task_id, versions.length, onNotify]);

  if (!activeTask) {
    return (
      <div className="copilot-container">
        <section className="welcome-hero" aria-label="Copilot welcome">
          <h1 className="welcome-title">Hello, Developer</h1>
          <p className="welcome-subtitle">What should we build and verify today?</p>

          {!activeProject && (
            <div className="assistant-row" style={{ marginTop: "12px" }}>
              <div className="assistant-avatar">
                <SparkleIcon size={16} />
              </div>
              <div className="assistant-card">
                <div className="card-header">
                  <span className="card-title">Workspace setup required</span>
                  <span className="badge warn">No authorized project</span>
                </div>
                <p className="muted-text">
                  Register and authorize a project workspace so Secure Token can anchor requirements, context snapshots, and sandboxed coding tools.
                </p>
                <div className="btn-row">
                  <button type="button" className="btn-primary" onClick={onOpenSettings}>
                    Configure workspace
                  </button>
                </div>
              </div>
            </div>
          )}

          <div className="suggestion-grid">
            <button
              type="button"
              className="suggestion-card"
              onClick={() => onPromptSuggestion("Implement input validation and unit tests for the module")}
            >
              <strong>Create a verified task</strong>
              <span>Start requirement analysis, clarification, and R2 approval gating.</span>
            </button>
            <button
              type="button"
              className="suggestion-card"
              onClick={() => onPromptSuggestion("Refactor configuration loader with strict schema checks")}
            >
              <strong>Scoped refactor</strong>
              <span>Capture a pre-execution snapshot and inspect change manifests.</span>
            </button>
            <button
              type="button"
              className="suggestion-card"
              onClick={onOpenSettings}
            >
              <strong>Manage workspace</strong>
              <span>Register a repository path or switch routing policy in Settings.</span>
            </button>
          </div>
        </section>
      </div>
    );
  }

  const latestVersion = versions.length > 0 ? versions[versions.length - 1] : null;
  const approvedVersion = versions.find(
    (v) => v.approval_state === "APPROVED" && v.readiness_state === "R2",
  );

  const submitRequirementDraft = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const document = JSON.parse(String(form.get("document") || "{}")) as {
        title?: string; description?: string; acceptance_criteria?: string[]; assumptions?: string[]; open_questions?: string[]; model?: string;
      };
      await api(`/api/tasks/${activeTask.task_id}/requirements`, {
        method: "POST",
        body: JSON.stringify({
          title: document.title || "Task requirements",
          description: document.description || activeTask.raw_request,
          readiness_state: "R1",
          formal_spec_json: { source_model: document.model || "qwen3:4b", open_questions: document.open_questions || [] },
          assumptions_json: document.assumptions || [],
          acceptance_criteria: (document.acceptance_criteria || []).map((description, index) => ({
            criterion_code: `AC-${String(index + 1).padStart(2, "0")}`, description, criticality: "MANDATORY",
          })),
        }),
      });
      onNotify("Requirement draft analyzed");
      await onRefreshAll();
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Requirement analysis failed", true);
    }
  };

  const submitClarificationAnswer = async (questionId: string) => {
    const text = (answerDrafts[questionId] || "").trim();
    if (!text) return;
    try {
      await api(`/api/requirements/questions/${questionId}/answers`, {
        method: "POST",
        body: JSON.stringify({ answer_text: text, answered_by: activeTask.user_id }),
      });
      setAnswerDrafts((prev) => ({ ...prev, [questionId]: "" }));
      onNotify("Clarification answer recorded");
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to record answer", true);
    }
  };

  const approveVersion = async (versionId: string) => {
    try {
      await api(`/api/requirements/${versionId}/approve`, {
        method: "POST",
        body: JSON.stringify({ approved_by: activeTask.user_id }),
      });
      onNotify("Requirement version approved at R2");
      await onRefreshAll();
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Approval blocked", true);
    }
  };

  const rejectVersion = async (versionId: string) => {
    if (!rejectReason.trim()) {
      onNotify("Provide a rejection reason first", true);
      return;
    }
    try {
      await api(`/api/requirements/${versionId}/reject`, {
        method: "POST",
        body: JSON.stringify({ rejected_by: activeTask.user_id, reason: rejectReason.trim() }),
      });
      setRejectReason("");
      onNotify("Requirement version rejected");
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Rejection failed", true);
    }
  };

  const capturePreSnapshot = async () => {
    try {
      await api(`/api/tasks/${activeTask.task_id}/snapshot`, { method: "POST" });
      onNotify("Pre-execution context snapshot captured");
      await onRefreshAll();
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Snapshot blocked", true);
    }
  };

  const capturePostSnapshot = async () => {
    try {
      const res = await api<PostSnapshotResult>(`/api/tasks/${activeTask.task_id}/snapshots/post`, {
        method: "POST",
      });
      setPostManifest(res);
      if (res.automatic_evaluation) setEvalResult({
        evaluation_run_id: res.automatic_evaluation.evaluation_run_id || "",
        status: res.automatic_evaluation.status,
      });
      onNotify(res.automatic_evaluation
        ? `Post-snapshot captured; Qwen evaluation: ${res.automatic_evaluation.status}${res.automatic_evaluation.error ? ` (${res.automatic_evaluation.error})` : ""}`
        : "Post-execution snapshot and change manifest captured");
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Post-snapshot failed", true);
    }
  };

  const runWorkspaceTool = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const args = JSON.parse(String(form.get("arguments") || "{}")) as Record<string, unknown>;
      const res = await api<ToolExecutionResult>("/api/tools/execute", {
        method: "POST",
        body: JSON.stringify({
          task_id: activeTask.task_id,
          user_id: activeTask.user_id,
          tool_name: form.get("tool"),
          arguments: args,
        }),
      });
      setToolOutput(res);
      onNotify(`${res.tool_name}: ${res.status}`);
      if (res.status === "SUCCESS" && ["create_file", "modify_file", "apply_patch", "run_command", "run_tests"].includes(res.tool_name)) {
        await capturePostSnapshot();
      }
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Tool execution failed", true);
    }
  };

  return (
    <div className="copilot-container">
      {/* User Prompt Turn */}
      <div className="copilot-turn">
        <div className="user-bubble-row">
          <div className="user-bubble">
            <p>{activeTask.raw_request}</p>
            <div className="turn-meta-row">
              <span className="badge accent">{activeTask.state}</span>
              {activeTask.final_outcome && <span className="badge ok">{activeTask.final_outcome}</span>}
              <span>Task <code>{activeTask.task_id.slice(0, 8)}</code></span>
              <span>
                Retries {activeTask.correction_budget_used}/{activeTask.correction_budget_total}
              </span>
              {routingDecision && (
                <span>
                  {routingDecision.provider_id} / {routingDecision.model_id}
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      {chatResponse && <div className="copilot-turn"><div className="assistant-row"><div className="assistant-avatar"><SparkleIcon size={16} /></div><div className="assistant-card" role="status"><p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{chatResponse.response}</p><span className="muted-text">{chatResponse.model}</span></div></div></div>}

      {/* Turn 1: Requirements & R2 Approval Gate */}
      <div className="copilot-turn">
        <div className="assistant-row">
          <div className="assistant-avatar">
            <SparkleIcon size={16} />
          </div>
          <div className="assistant-card">
            <div className="card-header">
              <div className="card-title">
                <span>Requirements &amp; R2 Approval Gate</span>
                {latestVersion && (
                  <>
                    <span className={`badge ${latestVersion.readiness_state === "R2" ? "ok" : "warn"}`}>
                      {latestVersion.readiness_state}
                    </span>
                    <span
                      className={`badge ${
                        latestVersion.approval_state === "APPROVED"
                          ? "ok"
                          : latestVersion.approval_state === "REJECTED"
                            ? "err"
                            : "warn"
                      }`}
                    >
                      {latestVersion.approval_state}
                    </span>
                  </>
                )}
              </div>
              {versions.length > 0 && (
                <button
                  type="button"
                  className="collapse-toggle"
                  onClick={() => setShowAllDetails((prev) => !prev)}
                >
                  {showAllDetails ? "Hide details" : "Inspect details"}
                </button>
              )}
            </div>

            {!latestVersion ? (
              <form className="inline-form" onSubmit={submitRequirementDraft}>
                <p className="muted-text">{loadingRequirementDocument ? "Qwen is preparing the editable requirement document…" : "Qwen prepared this requirement document from your request. Edit the document, then save it for readiness analysis."}</p>
                <textarea className="field" name="document" aria-label="Editable requirement document" rows={14}
                  value={requirementDocument} onChange={(event) => setRequirementDocument(event.target.value)}
                  placeholder="Qwen requirement document" required />
                <div className="btn-row">
                  <button type="submit" className="btn-primary" disabled={loadingRequirementDocument || !requirementDocument}>
                    Save and analyze document
                  </button>
                </div>
              </form>
            ) : (
              <>
                <div className="sub-item">
                  <div className="card-header">
                    <strong>Version v{latestVersion.version_no}</strong>
                    <code className="muted-text">{latestVersion.requirement_hash.slice(0, 16)}...</code>
                  </div>
                  <p style={{ margin: 0 }}>{latestVersion.description}</p>
                </div>

                {findings.length > 0 && (
                  <div className="sub-list">
                    {findings.map((finding) => (
                      <div key={finding.finding_id} className="sub-item">
                        <div className="card-header">
                          <span className="badge">{finding.finding_type}</span>
                          <span className={`badge ${finding.resolved ? "ok" : "warn"}`}>
                            {finding.category} · {finding.resolved ? "RESOLVED" : "OPEN"}
                          </span>
                        </div>
                        <span>{finding.description}</span>
                      </div>
                    ))}
                  </div>
                )}

                {questions.filter((q) => q.status === "OPEN").length > 0 && (
                  <div className="sub-list">
                    {questions
                      .filter((q) => q.status === "OPEN")
                      .map((question) => (
                        <div key={question.question_id} className="sub-item">
                          <strong>Clarification needed</strong>
                          <span>{question.question}</span>
                          <div className="field-row">
                            <input
                              className="field"
                              placeholder="Provide verified clarification..."
                              value={answerDrafts[question.question_id] || ""}
                              onChange={(event) =>
                                setAnswerDrafts((prev) => ({
                                  ...prev,
                                  [question.question_id]: event.target.value,
                                }))
                              }
                            />
                            <button
                              type="button"
                              className="btn-primary"
                              onClick={() => void submitClarificationAnswer(question.question_id)}
                            >
                              Submit answer
                            </button>
                          </div>
                        </div>
                      ))}
                  </div>
                )}

                {latestVersion.approval_state === "PENDING" && (
                  <div className="inline-form">
                    <div className="btn-row">
                      <button
                        type="button"
                        className="btn-primary"
                        disabled={latestVersion.readiness_state !== "R2"}
                        onClick={() => void approveVersion(latestVersion.requirement_version_id)}
                      >
                        Approve R2
                      </button>
                      <input
                        className="field"
                        style={{ maxWidth: "260px" }}
                        placeholder="Rejection reason"
                        value={rejectReason}
                        onChange={(event) => setRejectReason(event.target.value)}
                      />
                      <button
                        type="button"
                        className="btn-danger"
                        onClick={() => void rejectVersion(latestVersion.requirement_version_id)}
                      >
                        Reject
                      </button>
                    </div>
                  </div>
                )}

                {showAllDetails && (
                  <pre className="code-block">{JSON.stringify(versions, null, 2)}</pre>
                )}
              </>
            )}
          </div>
        </div>
      </div>

      {/* Turn 2: Context Snapshots & Change Manifest */}
      <div className="copilot-turn">
        <div className="assistant-row">
          <div className="assistant-avatar">
            <SparkleIcon size={16} />
          </div>
          <div className="assistant-card">
            <div className="card-header">
              <div className="card-title">
                <span>Project Context &amp; Snapshots</span>
                <span className={`badge ${approvedVersion ? "ok" : "warn"}`}>
                  {approvedVersion ? "R2 Gate Open" : "Blocked until R2 Approved"}
                </span>
              </div>
              <span className="muted-text">{snapshots.length} captured</span>
            </div>

            <div className="btn-row">
              <button type="button" className="btn-primary" onClick={() => void capturePreSnapshot()}>
                Capture Pre-Snapshot
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={snapshots.length === 0}
                onClick={() => void capturePostSnapshot()}
              >
                Capture Post-Snapshot &amp; Manifest
              </button>
            </div>

            {snapshots.length > 0 && (
              <div className="sub-list">
                {snapshots.map((snap) => (
                  <div key={snap.project_snapshot_id} className="sub-item">
                    <div className="card-header">
                      <span className="badge accent">{snap.snapshot_kind}</span>
                      <code>{snap.snapshot_hash.slice(0, 16)}...</code>
                    </div>
                    <span className="muted-text">
                      Git HEAD: {snap.git_head ? snap.git_head.slice(0, 10) : "unavailable"} · Dirty:{" "}
                      {snap.git_dirty === null ? "unknown" : snap.git_dirty ? "yes" : "no"}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {postManifest && (
              <pre className="code-block">
                {JSON.stringify(
                  {
                    manifest_id: postManifest.manifest_id,
                    manifest_hash: postManifest.manifest_hash,
                    changed_entries: postManifest.entries.filter((e) => e.change_type !== "UNCHANGED"),
                  },
                  null,
                  2,
                )}
              </pre>
            )}

            {reconstruction && reconstruction.historical_memory.length > 0 && (
              <div className="sub-item">
                <strong>Memory precedence ({reconstruction.precedence_rule})</strong>
                <span className="muted-text">
                  {reconstruction.historical_memory.length} conflicting historical memory entries subordinate to approved requirements.
                </span>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Turn 3: Controlled Coding Agent Tools */}
      {(showToolRunner || toolOperations.length > 0) && (
        <div className="copilot-turn">
          <div className="assistant-row">
            <div className="assistant-avatar">
              <TerminalIcon size={15} />
            </div>
            <div className="assistant-card">
              <div className="card-header">
                <div className="card-title">
                  <span>Controlled Workspace Tools</span>
                  <span className="badge">{toolOperations.length} operations</span>
                </div>
                <button type="button" className="collapse-toggle" onClick={onToggleToolRunner}>
                  {showToolRunner ? "Collapse runner" : "Open runner"}
                </button>
              </div>

              {showToolRunner && (
                <form className="inline-form" onSubmit={runWorkspaceTool}>
                  <div className="field-row">
                    <select className="field" name="tool" aria-label="Tool name" defaultValue="list_directory">
                      {TOOL_NAMES.map((tool) => (
                        <option key={tool} value={tool}>
                          {tool}
                        </option>
                      ))}
                    </select>
                    <button type="submit" className="btn-primary">
                      Execute tool
                    </button>
                  </div>
                  <textarea
                    className="field"
                    name="arguments"
                    defaultValue='{"path":"."}'
                    placeholder='{"path":"README.md"}'
                  />
                </form>
              )}

              {toolOutput && (
                <pre className="code-block">{JSON.stringify(toolOutput.output, null, 2)}</pre>
              )}

              {toolOperations.length > 0 && (
                <div className="sub-list">
                  {toolOperations.slice(-5).map((op) => (
                    <div key={op.operation_id} className="sub-item">
                      <div className="card-header">
                        <strong>{op.tool_name}</strong>
                        <span className={`badge ${op.status === "SUCCESS" ? "ok" : "err"}`}>
                          {op.status} · {op.isolation_level || "NONE"}
                        </span>
                      </div>
                      <span className="muted-text">
                        Operation <code>{op.operation_id.slice(0, 8)}</code> · {op.duration_ms} ms
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Turn 4: Authoritative Evaluation Gate */}
      <div className="copilot-turn">
        <div className="assistant-row">
          <div className="assistant-avatar">
            <SparkleIcon size={16} />
          </div>
          <div className="assistant-card">
            <div className="card-header">
              <div className="card-title">
                <span>Evaluation Authority Gate</span>
                {evalResult && (
                  <span className={`badge ${evalResult.status === "PASS" ? "ok" : "warn"}`}>
                    {evalResult.status}
                  </span>
                )}
              </div>
            </div>
            <p className="muted-text">The post-snapshot is evaluated automatically by qwen3:4b against the approved criteria. Secure Token applies its mandatory criterion gate to Qwen’s evidence-based results.</p>
          </div>
        </div>
      </div>
    </div>
  );
}
