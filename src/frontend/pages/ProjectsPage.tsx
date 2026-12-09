import { useEffect, useState } from "react";
import { api } from "../api";
import { Session } from "../components/AuthGate";
import { ConnectRepositoryForm } from "../components/ConnectRepositoryForm";
import { capabilities, Role, roleSummary } from "../rbac";
import { Project } from "../types";
import { formatMetric, Metric } from "./format";

type Quality = Record<string, Metric | number | Record<string, number>>;
type UsageTotals = {
  central?: Record<string, number | null>;
  local?: Record<string, number | null>;
  call_status_counts?: Record<string, number>;
  detail?: string;
};

const entries = (values?: Record<string, number | null>) =>
  Object.entries(values ?? {}).map(([k, v]) => `${k.replace(/_/g, " ")}: ${v ?? "not reported"}`).join(" · ") || "none";

type Props = {
  session: Session;
  projects: Project[];
  selectedProjectId: string;
  onSelectProject: (projectId: string) => void;
  onRefresh: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
};

const KPI_KEYS = ["task_success_rate", "first_pass_acceptance", "mandatory_critical_pass_rate", "recovery_success",
                  "handoff_rejection_rate", "file_conflict_rate"];


/** Projects the account belongs to, its role in each, project KPIs, and repository registration. */
export function ProjectsPage({ session, projects, selectedProjectId, onSelectProject, onRefresh, onNotify }: Props) {
  const [quality, setQuality] = useState<Quality | null>(null);
  const [usage, setUsage] = useState<UsageTotals | null>(null);
  const roleOf = (projectId: string): Role | null =>
    session.projects.find((p) => p.project_id === projectId)?.role ?? null;
  const selectedRole = roleOf(selectedProjectId);

  useEffect(() => {
    if (!selectedProjectId || !selectedRole) return;
    let cancelled = false;
    Promise.all([
      api<Quality>(`/api/v1/projects/${selectedProjectId}/quality`).catch(() => null),
      api<UsageTotals>(`/api/v1/projects/${selectedProjectId}/usage`).catch(() => null),
    ]).then(([q, u]) => {
      if (!cancelled) { setQuality(q); setUsage(u); }
    });
    return () => { cancelled = true; };
  }, [selectedProjectId, selectedRole]);

  return (
    <div className="copilot-container">
      <div className="drawer-section">
        <div className="card-header">
          <h3>Projects</h3>
          <span className="badge">{projects.length}</span>
        </div>
        {projects.length === 0 ? (
          <p className="muted-text">No projects yet. Connect a repository below to become its owner.</p>
        ) : (
          <div className="suggestion-grid" aria-label="Project list">
            {projects.map((project) => {
              const role = roleOf(project.project_id);
              return (
                <button type="button" key={project.project_id} className="suggestion-card"
                        aria-pressed={project.project_id === selectedProjectId}
                        onClick={() => onSelectProject(project.project_id)}>
                  <strong>{project.name}</strong>
                  <span className="badge accent">{role ?? "NO ACCESS"}</span>
                  <span>{project.is_authorized ? "Repository authorized" : "Repository not authorized"}</span>
                  <span>{roleSummary(role)}</span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {selectedProjectId && selectedRole && (
        <div className="drawer-section" aria-label="Project KPIs">
          <div className="card-header">
            <h3>Quality &amp; delivery KPIs</h3>
            <span className="badge">{selectedRole}</span>
          </div>
          {quality ? (
            <div className="suggestion-grid">
              {KPI_KEYS.map((key) => (
                <div key={key} className="suggestion-card">
                  <strong>{key.replace(/_/g, " ")}</strong>
                  <span>{formatMetric(quality[key] as Metric | undefined)}</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="muted-text">No quality data yet.</p>
          )}
          {capabilities(selectedRole).viewUsage && usage && (
            <div className="suggestion-grid" aria-label="Project usage">
              <div className="suggestion-card"><strong>Central model usage</strong><span>{entries(usage.central)}</span></div>
              <div className="suggestion-card"><strong>Local model usage</strong><span>{entries(usage.local)}</span></div>
              <div className="suggestion-card"><strong>Call outcomes</strong><span>{entries(usage.call_status_counts)}</span></div>
              {usage.detail && <div className="suggestion-card"><strong>Detail level</strong><span>{usage.detail}</span></div>}
            </div>
          )}
        </div>
      )}

      <ConnectRepositoryForm userId={session.account.user_id} onRefresh={onRefresh} onNotify={onNotify} />
    </div>
  );
}
