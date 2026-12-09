import { Session } from "../components/AuthGate";
import { PoolClaimPanel } from "../components/PoolClaimPanel";
import { capabilities } from "../rbac";
import { Project, Task } from "../types";

type Props = {
  session: Session;
  activeProject: Project | null;
  activeTask: Task | null;
  onNotify: (msg: string, isError?: boolean) => void;
};

/** Simulated insurance pool (spec 16). Claims are filed by the project OWNER; other roles see status only.
 *  Pool administration lives in the separate provider portal (/provider) with its own sign-in. */
export function InsurancePage({ session, activeProject, activeTask, onNotify }: Props) {
  const role = session.projects.find((p) => p.project_id === activeProject?.project_id)?.role ?? null;
  const can = capabilities(role);
  return (
    <div className="copilot-container">
      <div className="drawer-section">
        <div className="card-header">
          <h3>Simulated Insurance Pool</h3>
          <span className="badge warn">SIMULATION</span>
        </div>
        <p className="muted-text">
          {can.fileClaim
            ? "As project owner you can consent, file claims against verified task evidence, and appeal decisions."
            : "Claim filing is reserved for the project owner. You can follow claim status here."}
          {" "}Provider administrators use the <a href="/provider">provider portal</a>.
        </p>
      </div>
      <div className="drawer-section">
        <PoolClaimPanel session={session} activeProject={activeProject} activeTask={activeTask} onNotify={onNotify} />
      </div>
    </div>
  );
}
