/**
 * Which actions a project role is offered in the UI. This only hides controls a role cannot use; every action is
 * still authorized by the server (authz.require_project_role / enforce_core_access), which is the enforcement point.
 * Keep in step with identity_routes.NAVIGATION and the route guards.
 */
export type Role = "OWNER" | "ADMIN" | "MEMBER" | "VIEWER";
export type Page = "workspace" | "projects" | "team" | "insurance" | "governance";

export type Capabilities = {
  createTask: boolean;
  connectRepository: boolean;
  viewMembers: boolean;
  manageTeam: boolean;
  inviteAdmin: boolean;
  manageAgents: boolean;
  viewAgents: boolean;
  approveSnapshot: boolean;
  waiveArtifact: boolean;
  acceptArtifact: boolean;
  createPlan: boolean;
  review: boolean;
  approveCorrection: boolean;
  fileClaim: boolean;
  viewUsage: boolean;
  viewSecurityEvents: boolean;
  readOnly: boolean;
};

const NONE: Capabilities = {
  createTask: false, connectRepository: false, viewMembers: false, manageTeam: false, inviteAdmin: false,
  manageAgents: false, viewAgents: false, approveSnapshot: false, waiveArtifact: false, acceptArtifact: false,
  createPlan: false, review: false, approveCorrection: false, fileClaim: false, viewUsage: false,
  viewSecurityEvents: false, readOnly: true,
};

export function capabilities(role: Role | null | undefined): Capabilities {
  switch (role) {
    case "OWNER":
      return { ...NONE, createTask: true, connectRepository: true, viewMembers: true, manageTeam: true,
               inviteAdmin: true, manageAgents: true, viewAgents: true, approveSnapshot: true, waiveArtifact: true,
               acceptArtifact: true, createPlan: true, review: true, approveCorrection: true, fileClaim: true,
               viewUsage: true, viewSecurityEvents: true, readOnly: false };
    case "ADMIN":
      return { ...NONE, createTask: true, connectRepository: true, viewMembers: true, manageTeam: true,
               manageAgents: true, viewAgents: true, approveSnapshot: true, waiveArtifact: true, acceptArtifact: true,
               createPlan: true, review: true, approveCorrection: true, viewUsage: true, viewSecurityEvents: true,
               readOnly: false };
    case "MEMBER":
      return { ...NONE, createTask: true, viewMembers: true, viewAgents: true, acceptArtifact: true, createPlan: true,
               review: true, viewUsage: true, readOnly: false };
    case "VIEWER":
      return { ...NONE, viewUsage: true };
    default:
      return NONE;
  }
}

export const PAGE_LABELS: Record<Page, string> = {
  workspace: "Workspace",
  projects: "Projects",
  team: "Team",
  insurance: "Insurance",
  governance: "Governance",
};

/** Every page is reachable (each shows a read-only or access notice); the order is the role's working order. */
export function pagesFor(role: Role | null | undefined): Page[] {
  switch (role) {
    case "OWNER":
    case "ADMIN":
      return ["workspace", "projects", "team", "governance", "insurance"];
    case "MEMBER":
      return ["workspace", "governance", "projects", "team", "insurance"];
    case "VIEWER":
      return ["projects", "workspace", "governance", "team", "insurance"];
    default:
      return ["projects", "workspace"];
  }
}

export function roleSummary(role: Role | null | undefined): string {
  switch (role) {
    case "OWNER": return "Full control: team, agents, approvals, waivers, budgets and claims.";
    case "ADMIN": return "Manage team and agents, approve snapshots and waivers. Ownership and claims stay with the owner.";
    case "MEMBER": return "Create tasks, accept artifacts, plan and review others' work.";
    case "VIEWER": return "Read-only access to tasks, governance state and usage.";
    default: return "You are not a member of this project.";
  }
}
