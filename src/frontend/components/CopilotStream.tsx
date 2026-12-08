import { FormEvent, useMemo, useState } from "react";
import { api } from "../api";
import {
  ClarificationQuestion,
  ContextReconstruction,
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
import { MarkdownPreview } from "./MarkdownPreview";
import { EvaluationResult, type Evaluation } from "./EvaluationResult";
import { EvaluationChecksEditor } from "./EvaluationChecksEditor";
import { CheckDraft, draftsFromFormalSpec, draftsToPayload, validateDrafts } from "./evaluationChecks";

type CopilotStreamProps = {
  activeProject: Project | null;
  activeTask: Task | null;
  analyzing: boolean;
  analysisError: string | null;
  versions: RequirementVersion[];
  findings: RequirementFinding[];
  questions: ClarificationQuestion[];
  snapshots: ProjectSnapshot[];
  reconstruction: ContextReconstruction | null;
  toolOperations: ToolOperation[];
  routingDecision: RoutingDecision | null;
  taskChatResponse: { response: string; model: string } | null;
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
  analyzing,
  analysisError,
  versions,
  findings,
  questions,
  toolOperations,
  routingDecision,
  taskChatResponse,
  showToolRunner,
  onToggleToolRunner,
  onPromptSuggestion,
  onOpenSettings,
  onRefreshTaskData,
  onRefreshAll,
  onNotify,
}: CopilotStreamProps) {
  const [editorMode, setEditorMode] = useState<"preview" | "edit">("preview");
  const [editedMarkdown, setEditedMarkdown] = useState<string | null>(null);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "failed">("idle");
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const [generatedDocs, setGeneratedDocs] = useState<{ prd: string; architecture: string; sdd: string } | null>(null);
  const [handoffResult, setHandoffResult] = useState<Evaluation | null>(null);
  const [toolOutput, setToolOutput] = useState<ToolExecutionResult | null>(null);
  const [answerDrafts, setAnswerDrafts] = useState<Record<string, string>>({});
  const [rejectReason, setRejectReason] = useState("");
  const [editedChecks, setEditedChecks] = useState<CheckDraft[] | null>(null);

  const latestVersion = versions.length > 0 ? versions[versions.length - 1] : null;
  const viewedVersion =
    (selectedVersionId ? versions.find((v) => v.requirement_version_id === selectedVersionId) : null) || latestVersion;
  const draftMarkdown = editedMarkdown ?? (viewedVersion?.description || "");
  const viewedFormalSpec = viewedVersion?.formal_spec_json;
  const initialChecks = useMemo(() => draftsFromFormalSpec(viewedFormalSpec), [viewedFormalSpec]);
  const checkDrafts = editedChecks ?? initialChecks;
  const checksReadOnly = viewedVersion?.approval_state === "APPROVED";
  const checksError = checksReadOnly ? null : validateDrafts(checkDrafts);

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
                  Register and authorize a project workspace so Secure Token can analyze your repository and generate a structured requirements review.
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
              <strong>Analyze &amp; review a task</strong>
              <span>Inspect the connected repository and generate a Qwen requirements review.</span>
            </button>
            <button
              type="button"
              className="suggestion-card"
              onClick={() => onPromptSuggestion("Refactor configuration loader with strict schema checks")}
            >
              <strong>Scoped refactor</strong>
              <span>Review repository findings, edit Markdown, and approve before document generation.</span>
            </button>
            <button type="button" className="suggestion-card" onClick={onOpenSettings}>
              <strong>Manage workspace</strong>
              <span>Register a repository path or switch routing policy in Settings.</span>
            </button>
          </div>
        </section>
      </div>
    );
  }

  const versionLabel = (v: RequirementVersion) =>
    String((v.formal_spec_json as Record<string, unknown> | undefined)?.review_version || `1.${v.version_no - 1}`);

  const isLatestApproved =
    latestVersion?.approval_state === "APPROVED" && latestVersion?.readiness_state === "R2";

  const retryAnalysis = async () => {
    try {
      await api(`/api/tasks/${activeTask.task_id}/analyze-review`, { method: "POST" });
      await onRefreshAll();
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
      onNotify("Repository analyzed and Qwen review generated");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Repository analysis failed", true);
    }
  };

  const saveAndReevaluate = async () => {
    if (!draftMarkdown.trim()) return;
    if (checksError) {
      onNotify(checksError, true);
      return;
    }
    setSaveState("saving");
    try {
      const next = await api<RequirementVersion>(`/api/tasks/${activeTask.task_id}/review/reevaluate`, {
        method: "POST",
        body: JSON.stringify({
          markdown: draftMarkdown,
          actor_user_id: activeTask.user_id,
          // Always the full object (`{}` when all removed) so the user's edits are authoritative.
          evaluation_checks: draftsToPayload(checkDrafts),
        }),
      });
      setSaveState("saved");
      setSelectedVersionId(next.requirement_version_id);
      setEditedChecks(null);
      setGeneratedDocs(null);
      setHandoffResult(null);
      onNotify(`Saved and reevaluated as v${versionLabel(next)}`);
      await onRefreshAll();
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
    } catch (err) {
      setSaveState("failed");
      onNotify(err instanceof Error ? err.message : "Failed to save review", true);
    }
  };

  const approveVersion = async (versionId: string) => {
    try {
      await api(`/api/requirements/${versionId}/approve`, {
        method: "POST",
        body: JSON.stringify({ approved_by: activeTask.user_id }),
      });
      onNotify("Requirements review accepted at R2");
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
      onNotify("Requirements review rejected");
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Rejection failed", true);
    }
  };

  const generateDocuments = async () => {
    try {
      const res = await api<{ documents: { prd: string; architecture: string; sdd: string } }>(
        `/api/tasks/${activeTask.task_id}/generate-documents`,
        { method: "POST" },
      );
      setGeneratedDocs(res.documents);
      onNotify("PRD, Architecture, and SDD generated");
      await onRefreshAll();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Document generation blocked", true);
    }
  };

  const acceptAndHandoff = async () => {
    try {
      const res = await api<Evaluation>(`/api/tasks/${activeTask.task_id}/handoff`, {
        method: "POST",
      });
      setHandoffResult(res);
      onNotify(`Handoff completed — Post-snapshot evaluated: ${res.evaluation_status}`);
      await onRefreshAll();
      await onRefreshTaskData(activeTask.task_id, activeTask.user_id);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Handoff blocked", true);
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
              {routingDecision && (
                <span>
                  {routingDecision.provider_id} / {routingDecision.model_id}
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* LLM Chat Response Turn */}
      {taskChatResponse && (
        <div className="copilot-turn">
          <div className="assistant-row">
            <div className="assistant-avatar">
              <SparkleIcon size={16} />
            </div>
            <div className="assistant-card">
              <div className="card-header">
                <span className="card-title">Secure Token response</span>
                <span className="badge accent">{taskChatResponse.model}</span>
              </div>
              <p className="muted-text">{taskChatResponse.response}</p>
            </div>
          </div>
        </div>
      )}

      {/* Progress / Error State */}
      {analyzing && (
        <div className="copilot-turn">
          <div className="assistant-row">
            <div className="assistant-avatar">
              <SparkleIcon size={16} />
            </div>
            <div className="assistant-card">
              <span className="card-title">Analyzing repository &amp; generating Qwen review...</span>
              <p className="muted-text">Reading authorized repository files and preparing structured Markdown review v1.0.</p>
            </div>
          </div>
        </div>
      )}

      {analysisError && !analyzing && (
        <div className="copilot-turn">
          <div className="assistant-row">
            <div className="assistant-avatar">
              <SparkleIcon size={16} />
            </div>
            <div className="assistant-card">
              <div className="card-header">
                <span className="card-title">Repository analysis failed</span>
                <span className="badge err">Blocked</span>
              </div>
              <p className="muted-text">{analysisError}</p>
              <div className="btn-row">
                <button type="button" className="btn-primary" onClick={() => void retryAnalysis()}>
                  Retry analysis
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Turn 1: Editable Markdown Requirements Review */}
      <div className="copilot-turn">
        <div className="assistant-row">
          <div className="assistant-avatar">
            <SparkleIcon size={16} />
          </div>
          <div className="assistant-card">
            <div className="card-header">
              <div className="card-title">
                <span>Requirements Review</span>
                {viewedVersion && (
                  <>
                    <span className="badge accent">v{versionLabel(viewedVersion)}</span>
                    <span
                      className={`badge ${
                        viewedVersion.approval_state === "APPROVED"
                          ? "ok"
                          : viewedVersion.approval_state === "REJECTED"
                            ? "err"
                            : "warn"
                      }`}
                    >
                      {viewedVersion.approval_state}
                    </span>
                  </>
                )}
              </div>

              {versions.length > 0 && (
                <select
                  className="field"
                  style={{ width: "auto", padding: "5px 10px" }}
                  aria-label="Review version history"
                  value={viewedVersion?.requirement_version_id || ""}
                  onChange={(e) => {
                    setSelectedVersionId(e.target.value);
                    setEditedMarkdown(null);
                    setEditedChecks(null);
                    setSaveState("idle");
                  }}
                >
                  {versions.map((v) => (
                    <option key={v.requirement_version_id} value={v.requirement_version_id}>
                      v{versionLabel(v)} ({v.approval_state})
                    </option>
                  ))}
                </select>
              )}
            </div>

            {!viewedVersion ? (
              <div className="inline-form">
                <p className="muted-text">
                  No requirements review has been generated for this task yet.
                </p>
                <div className="btn-row">
                  <button type="button" className="btn-primary" onClick={() => void retryAnalysis()}>
                    Analyze repository &amp; generate review
                  </button>
                </div>
              </div>
            ) : (
              <>
                <div className="md-toolbar">
                  <div className="md-tabs" role="tablist">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={editorMode === "preview"}
                      className={`md-tab${editorMode === "preview" ? " active" : ""}`}
                      onClick={() => setEditorMode("preview")}
                    >
                      Preview
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={editorMode === "edit"}
                      className={`md-tab${editorMode === "edit" ? " active" : ""}`}
                      onClick={() => setEditorMode("edit")}
                    >
                      Edit Markdown
                    </button>
                  </div>
                  <span className={saveState === "failed" ? "badge err" : "muted-text"}>
                    {saveState === "saving" && "Saving..."}
                    {saveState === "saved" && "Saved"}
                    {saveState === "failed" && "Save failed"}
                  </span>
                </div>

                {editorMode === "edit" ? (
                  <textarea
                    className="field md-editor-textarea"
                    aria-label="Requirements review Markdown editor"
                    value={draftMarkdown}
                    onChange={(e) => {
                      setEditedMarkdown(e.target.value);
                      setSaveState("idle");
                    }}
                  />
                ) : (
                  <MarkdownPreview markdown={draftMarkdown} />
                )}

                <EvaluationChecksEditor
                  drafts={checkDrafts}
                  readOnly={checksReadOnly}
                  onChange={(next) => {
                    setEditedChecks(next);
                    setSaveState("idle");
                  }}
                />

                <div className="btn-row">
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={saveState === "saving" || Boolean(checksError)}
                    onClick={() => void saveAndReevaluate()}
                  >
                    Save &amp; Reevaluate
                  </button>
                  {viewedVersion.approval_state === "PENDING" && (
                    <>
                      <button
                        type="button"
                        className="btn-primary"
                        onClick={() => void approveVersion(viewedVersion.requirement_version_id)}
                      >
                        Accept Review v{versionLabel(viewedVersion)}
                      </button>
                      <input
                        className="field"
                        style={{ maxWidth: "220px" }}
                        placeholder="Rejection reason"
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                      />
                      <button
                        type="button"
                        className="btn-danger"
                        onClick={() => void rejectVersion(viewedVersion.requirement_version_id)}
                      >
                        Reject
                      </button>
                    </>
                  )}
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
              </>
            )}
          </div>
        </div>
      </div>

      {/* Turn 2: Document Generation & Harness Handoff Gates */}
      <div className="copilot-turn">
        <div className="assistant-row">
          <div className="assistant-avatar">
            <SparkleIcon size={16} />
          </div>
          <div className="assistant-card">
            <div className="card-header">
              <span className="card-title">Document Generation &amp; Harness Handoff</span>
              <span className={`badge ${isLatestApproved ? "ok" : "warn"}`}>
                {isLatestApproved ? "Review Accepted" : "Accept Review First"}
              </span>
            </div>
            <p className="muted-text">
              PRD, Architecture, and SDD documents are generated only after the current requirements review version is accepted. Harness handoff runs only after those documents are accepted.
            </p>
            <div className="btn-row">
              <button
                type="button"
                className="btn-primary"
                disabled={!isLatestApproved}
                onClick={() => void generateDocuments()}
              >
                Generate PRD / Architecture / SDD
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={!isLatestApproved || !generatedDocs}
                onClick={() => void acceptAndHandoff()}
              >
                Accept Documents &amp; Send to Harness
              </button>
            </div>

            {generatedDocs && (
              <div className="sub-list">
                <div className="sub-item">
                  <strong>Generated Documents Ready</strong>
                  <MarkdownPreview markdown={`${generatedDocs.prd}\n${generatedDocs.architecture}\n${generatedDocs.sdd}`} />
                </div>
              </div>
            )}

            {handoffResult && <EvaluationResult evaluation={handoffResult} />}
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
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
