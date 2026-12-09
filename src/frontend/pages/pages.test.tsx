import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Session } from "../components/AuthGate";
import { Role } from "../rbac";
import { Project, Task } from "../types";
import { formatMetric } from "./format";
import { GovernancePage } from "./GovernancePage";
import { InsurancePage } from "./InsurancePage";
import { ProjectsPage } from "./ProjectsPage";
import { AgentsSection, TeamPage } from "./TeamPage";

const project: Project = { project_id: "p1", owner_user_id: "u1", name: "Demo", repository_path: "/repo",
                           is_authorized: true, created_at: "2026-01-01T00:00:00Z" };
const task = { task_id: "t1", project_id: "p1", raw_request: "fix bug", state: "CREATED" } as Task;
const noop = () => undefined;
const refresh = async () => undefined;

function session(role: Role | null): Session {
  return {
    account: { user_id: "u1", email: "a@example.test", display_name: "Ada", account_status: "ACTIVE", totp_enabled: true },
    projects: role ? [{ project_id: "p1", name: "Demo", role, dashboard_route: "/p/p1" }] : [],
  };
}

describe("Projects page", () => {
  it("shows the caller's role per project and always offers repository registration", () => {
    for (const role of ["OWNER", "ADMIN", "MEMBER", "VIEWER"] as Role[]) {
      const html = renderToStaticMarkup(
        <ProjectsPage session={session(role)} projects={[project]} selectedProjectId="p1" onSelectProject={noop}
                      onRefresh={refresh} onNotify={noop} />);
      expect(html).toContain(role);
      expect(html).toContain("Connect repository");
    }
  });

  it("never shows an empty ratio as 0%", () => {
    expect(formatMetric({ key: "k", formula: "", numerator: 0, denominator: 0, value: null })).toBe("n/a");
    expect(formatMetric({ key: "k", formula: "", numerator: 3, denominator: 4, value: 0.75 })).toBe("75% (3/4)");
  });
});

describe("Team page by role", () => {
  const render = (role: Role) => renderToStaticMarkup(<TeamPage session={session(role)} activeProject={project} onNotify={noop} />);

  it("OWNER and ADMIN can invite and manage agents", () => {
    for (const role of ["OWNER", "ADMIN"] as Role[]) {
      const html = render(role);
      expect(html).toContain(">Invite<");
      expect(html).toContain("Create agent");
    }
  });

  it("MEMBER sees agents read-only and cannot invite", () => {
    const html = render("MEMBER");
    expect(html).not.toContain("Create agent");
    expect(html).not.toContain(">Invite<");
  });

  it("VIEWER gets a notice instead of the member directory and agent controls", () => {
    const html = render("VIEWER");
    expect(html).not.toContain("Create agent");
    expect(renderToStaticMarkup(<AgentsSection projectId="p1" role="VIEWER" onNotify={noop} />))
      .toContain("visible to project members");
  });

  it("asks non-members to pick a project", () => {
    expect(renderToStaticMarkup(<TeamPage session={session(null)} activeProject={project} onNotify={noop} />))
      .toContain("Select a project you belong to");
  });
});

describe("Insurance and governance pages by role", () => {
  it("only the owner is told they can file claims", () => {
    const owner = renderToStaticMarkup(<InsurancePage session={session("OWNER")} activeProject={project} activeTask={task} onNotify={noop} />);
    const member = renderToStaticMarkup(<InsurancePage session={session("MEMBER")} activeProject={project} activeTask={task} onNotify={noop} />);
    expect(owner).toContain("file claims");
    expect(member).toContain("reserved for the project owner");
    expect(owner).toContain("SIMULATION");
  });

  it("governance marks read-only roles and needs a selected task", () => {
    expect(renderToStaticMarkup(<GovernancePage session={session("VIEWER")} activeProject={project} activeTask={null} onNotify={noop} />))
      .toContain("Actions are hidden for read-only roles");
    expect(renderToStaticMarkup(<GovernancePage session={session("OWNER")} activeProject={project} activeTask={null} onNotify={noop} />))
      .toContain("Select a task");
  });
});
