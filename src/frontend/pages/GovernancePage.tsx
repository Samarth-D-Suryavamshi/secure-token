import { Session } from "../components/AuthGate";
import { WorkflowPanel } from "../components/WorkflowPanel";
import { capabilities, roleSummary } from "../rbac";
import { Project, Task } from "../types";

type Props = {
  session: Session;
  activeProject: Project | null;
  activeTask: Task | null;
  onNotify: (msg: string, isError?: boolean) => void;
};

/** Artifacts, snapshots, plans, reviews, quality and usage for the selected task. */
export function GovernancePage({ session, activeProject, activeTask, onNotify }: Props) {
  const role = session.projects.find((p) => p.project_id === activeProject?.project_id)?.role ?? null;
  if (!activeProject || !role) {
    return <div className="copilot-container"><div className="drawer-section"><p className="muted-text">Select a project you belong to.</p></div></div>;
  }
  return (
    <div className="copilot-container">
      <div className="drawer-section">
        <div className="card-header">
          <h3>Task governance</h3>
          <span className="badge accent">{role}</span>
        </div>
        <p className="muted-text">{roleSummary(role)}{capabilities(role).readOnly ? " Actions are hidden for read-only roles." : ""}</p>
      </div>
      {activeTask ? (
        <WorkflowPanel key={activeTask.task_id} taskId={activeTask.task_id} projectId={activeProject.project_id}
                       role={role} onNotify={onNotify} />
      ) : (
        <div className="drawer-section">
          <p className="muted-text">Select a task in the sidebar to see its artifacts, snapshots, plans, reviews and quality.</p>
        </div>
      )}
    </div>
  );
}
