import { FormEvent, useState } from "react";
import { api } from "../api";
import { ActiveDrawer, Project, RoutingDecision, Task } from "../types";
import { Session } from "./AuthGate";
import { CloseIcon, InsuranceShieldIcon, SettingsIcon, WorkflowIcon } from "./Icons";
import { PoolClaimPanel } from "./PoolClaimPanel";
import { TeamPanel } from "./TeamPanel";
import { WorkflowPanel } from "./WorkflowPanel";
import { repositorySourcePayload } from "../repositorySource";

type TopBarDrawersProps = {
  drawer: ActiveDrawer;
  onClose: () => void;
  session: Session;
  activeProject: Project | null;
  activeTask: Task | null;
  routingPolicy: "fixed" | "cost_transfer";
  executionClass: "CENTRAL" | "LOCAL";
  onChangeRoutingConfig: (policy: "fixed" | "cost_transfer", executionClass: "CENTRAL" | "LOCAL") => void;
  onDecideRoute: (policy: "fixed" | "cost_transfer", executionClass: "CENTRAL" | "LOCAL") => Promise<RoutingDecision | null>;
  onRefresh: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
  onSignOut: () => Promise<void>;
};

export function TopBarDrawers({
  drawer,
  onClose,
  session,
  activeProject,
  activeTask,
  routingPolicy,
  executionClass,
  onChangeRoutingConfig,
  onDecideRoute,
  onRefresh,
  onNotify,
  onSignOut,
}: TopBarDrawersProps) {
  const [registering, setRegistering] = useState(false);
  const membership = session.projects.find((p) => p.project_id === activeProject?.project_id);

  const submitProject = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setRegistering(true);
    try {
      const repositorySource = String(form.get("repository") || "").trim();
      await api("/api/projects", {
        method: "POST",
        body: JSON.stringify({
          owner_user_id: session.account.user_id,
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

  if (drawer === "none") return null;

  return (
    <div className="drawer-backdrop" onClick={onClose} role="dialog" aria-modal="true">
      <div className="drawer-panel" onClick={(event) => event.stopPropagation()}>
        <div className="drawer-header">
          <h2>
            {drawer === "claim" ? (
              <>
                <InsuranceShieldIcon />
                <span>Simulated Insurance Pool</span>
              </>
            ) : drawer === "workflow" ? (
              <>
                <WorkflowIcon />
                <span>Task governance</span>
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
            <PoolClaimPanel session={session} activeProject={activeProject} activeTask={activeTask} onNotify={onNotify} />
          ) : drawer === "workflow" ? (
            activeTask && activeProject && membership ? (
              <WorkflowPanel key={activeTask.task_id} taskId={activeTask.task_id} projectId={activeProject.project_id}
                             role={membership.role} onNotify={onNotify} />
            ) : (
              <div className="drawer-section">
                <p className="muted-text">Select a task to see its artifacts, snapshots, plans, reviews and quality.</p>
              </div>
            )
          ) : (
            <>
              <div className="drawer-section">
                <div className="card-header">
                  <h3>Account</h3>
                  {session.account.totp_enabled ? <span className="badge ok">MFA on</span> : <span className="badge warn">MFA off</span>}
                </div>
                <p className="muted-text">{session.account.display_name} · {session.account.email}</p>
                <div className="btn-row">
                  <button type="button" className="btn-secondary" onClick={() => void onSignOut()}>Sign out</button>
                </div>
              </div>

              <div className="drawer-section">
                <h3>Register &amp; authorize workspace</h3>
                <form className="inline-form" onSubmit={submitProject}>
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

              {activeProject && membership && (
                <TeamPanel projectId={activeProject.project_id} role={membership.role}
                           currentUserId={session.account.user_id} onNotify={onNotify} />
              )}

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
        </div>
      </div>
    </div>
  );
}
