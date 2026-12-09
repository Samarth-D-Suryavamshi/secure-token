import { FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { Session } from "../components/AuthGate";
import { TeamPanel } from "../components/TeamPanel";
import { capabilities, Role, roleSummary } from "../rbac";
import { Project } from "../types";

type Agent = { agent_id: string; agent_name: string; agent_type: string; status: string };
type Grant = {
  grant_id: string; agent_id: string; allowed_tools: string[]; model_classes: string[];
  max_calls: number | null; expires_at: string; revoked_at: string | null; grant_version: number;
};

const AGENT_TYPES = ["CONTEXT_CURATOR", "PLANNER", "IMPLEMENTER", "TESTER", "REVIEWER", "DOC_GENERATOR"];

type Props = {
  session: Session;
  activeProject: Project | null;
  onNotify: (msg: string, isError?: boolean) => void;
};

/** Agents and their least-privilege grants (spec 02/09). Grants are short-lived; the server enforces every rule. */
export function AgentsSection({ projectId, role, onNotify }: { projectId: string; role: Role; onNotify: Props["onNotify"] }) {
  const can = capabilities(role);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [grants, setGrants] = useState<Grant[]>([]);

  const load = useCallback(async () => {
    if (!can.viewAgents) return;
    try {
      setAgents(await api<Agent[]>(`/api/v1/projects/${projectId}/agents`));
      setGrants(can.manageAgents ? await api<Grant[]>(`/api/v1/projects/${projectId}/agent-grants`) : []);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Unable to load agents", true);
    }
  }, [projectId, can.viewAgents, can.manageAgents, onNotify]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const createAgent = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      await api(`/api/v1/projects/${projectId}/agents`, {
        method: "POST", body: JSON.stringify({ agent_name: form.get("agent_name"), agent_type: form.get("agent_type") }),
      });
      onNotify("Agent created");
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Agent creation failed", true);
    }
  };

  const grant = async (agentId: string) => {
    try {
      await api(`/api/v1/projects/${projectId}/agent-grants`, {
        method: "POST", body: JSON.stringify({ agent_id: agentId, model_classes: ["LOCAL"], expires_in_minutes: 120 }),
      });
      onNotify("Grant issued for 120 minutes (local models only)");
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Grant failed", true);
    }
  };

  const revoke = async (grantId: string) => {
    try {
      await api(`/api/v1/projects/${projectId}/agent-grants/${grantId}/revoke`, { method: "POST" });
      onNotify("Grant revoked");
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Revoke failed", true);
    }
  };

  if (!can.viewAgents) {
    return (
      <div className="drawer-section">
        <h3>Agents</h3>
        <p className="muted-text">Agent identities are visible to project members.</p>
      </div>
    );
  }

  const liveGrants = (agentId: string) => grants.filter((g) => g.agent_id === agentId && !g.revoked_at);
  return (
    <div className="drawer-section" aria-label="Agents">
      <div className="card-header">
        <h3>Agents</h3>
        <span className="badge">{agents.length}</span>
      </div>
      {agents.length === 0 && <p className="muted-text">No agents. Plans assign work to members until agents exist.</p>}
      <div className="sub-list">
        {agents.map((agent) => (
          <div key={agent.agent_id} className="sub-item">
            <div className="card-header">
              <span>{agent.agent_name}</span>
              <span className="badge">{agent.agent_type}</span>
            </div>
            {can.manageAgents && (
              <>
                {liveGrants(agent.agent_id).map((g) => (
                  <div key={g.grant_id} className="btn-row">
                    <span className="muted-text">
                      v{g.grant_version} · {g.model_classes.join("/") || "no models"} · until {new Date(g.expires_at).toLocaleTimeString()}
                    </span>
                    <button type="button" className="btn-danger" onClick={() => void revoke(g.grant_id)}>Revoke</button>
                  </div>
                ))}
                {liveGrants(agent.agent_id).length === 0 && (
                  <button type="button" className="btn-secondary" onClick={() => void grant(agent.agent_id)}>Issue grant</button>
                )}
              </>
            )}
          </div>
        ))}
      </div>
      {can.manageAgents && (
        <form className="inline-form" onSubmit={createAgent}>
          <input className="field" name="agent_name" placeholder="Agent name" aria-label="Agent name" required />
          <select className="field" name="agent_type" aria-label="Agent type" defaultValue="IMPLEMENTER">
            {AGENT_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
          <button type="submit" className="btn-primary">Create agent</button>
        </form>
      )}
    </div>
  );
}

export function TeamPage({ session, activeProject, onNotify }: Props) {
  const role = session.projects.find((p) => p.project_id === activeProject?.project_id)?.role ?? null;
  if (!activeProject || !role) {
    return (
      <div className="copilot-container">
        <div className="drawer-section"><p className="muted-text">Select a project you belong to.</p></div>
      </div>
    );
  }
  return (
    <div className="copilot-container">
      <div className="drawer-section">
        <div className="card-header">
          <h3>{activeProject.name} · team</h3>
          <span className="badge accent">{role}</span>
        </div>
        <p className="muted-text">{roleSummary(role)}</p>
      </div>
      <TeamPanel projectId={activeProject.project_id} role={role} currentUserId={session.account.user_id} onNotify={onNotify} />
      <AgentsSection projectId={activeProject.project_id} role={role} onNotify={onNotify} />
    </div>
  );
}
