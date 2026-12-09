import { describe, expect, it } from "vitest";
import { capabilities, consoleFor, Role, View, viewsFor } from "./rbac";

const ROLES: Role[] = ["OWNER", "ADMIN", "MEMBER", "VIEWER"];

// Mirrors the server guards: OWNER/ADMIN for waivers, snapshot approval, corrections and agent grants;
// OWNER only for claims and ADMIN invitations; WRITERS (not VIEWER) for tasks, plans, artifacts and review.
const MATRIX: Record<string, Role[]> = {
  createTask: ["OWNER", "ADMIN", "MEMBER"],
  connectRepository: ["OWNER", "ADMIN"],
  manageTeam: ["OWNER", "ADMIN"],
  inviteAdmin: ["OWNER"],
  transferOwnership: ["OWNER"],
  manageAgents: ["OWNER", "ADMIN"],
  viewAgents: ["OWNER", "ADMIN", "MEMBER"],
  approveSnapshot: ["OWNER", "ADMIN"],
  waiveArtifact: ["OWNER", "ADMIN"],
  acceptArtifact: ["OWNER", "ADMIN", "MEMBER"],
  createPlan: ["OWNER", "ADMIN", "MEMBER"],
  review: ["OWNER", "ADMIN", "MEMBER"],
  approveCorrection: ["OWNER", "ADMIN"],
  fileClaim: ["OWNER", "ADMIN"],
  viewUsage: ["OWNER", "ADMIN", "MEMBER", "VIEWER"],
  viewSecurityEvents: ["OWNER", "ADMIN"],
};

describe("role capability matrix", () => {
  for (const [action, allowed] of Object.entries(MATRIX)) {
    it(`${action} is offered only to ${allowed.join("/")}`, () => {
      for (const role of ROLES) {
        expect(capabilities(role)[action as keyof ReturnType<typeof capabilities>], `${role} ${action}`)
          .toBe(allowed.includes(role));
      }
    });
  }

  it("treats a missing role as no access and VIEWER as read-only", () => {
    const none = capabilities(null);
    expect(Object.entries(none).filter(([k, v]) => k !== "readOnly" && v)).toEqual([]);
    expect(none.readOnly).toBe(true);
    expect(capabilities("VIEWER").readOnly).toBe(true);
    expect(capabilities("MEMBER").readOnly).toBe(false);
  });

  it("gives every role its own console with a distinct name and home", () => {
    const names = ROLES.map((role) => consoleFor(role).name);
    expect(new Set(names).size).toBe(ROLES.length);
    expect(consoleFor("OWNER").home).toBe("overview");
    expect(consoleFor("MEMBER").home).toBe("workspace");
    expect(consoleFor(null).home).toBe("projects");
    for (const role of [...ROLES, null]) expect(viewsFor(role)).toContain(consoleFor(role).home);
  });

  it("only shows a role the pages it can use", () => {
    const has = (role: Role, view: View) => viewsFor(role).includes(view);
    expect(ROLES.filter((role) => has(role, "insurance"))).toEqual(["OWNER", "ADMIN"]);
    expect(ROLES.filter((role) => has(role, "security"))).toEqual(["OWNER", "ADMIN"]);
    expect(ROLES.filter((role) => has(role, "agents"))).toEqual(["OWNER", "ADMIN", "MEMBER"]);
    expect(ROLES.filter((role) => has(role, "workspace"))).toEqual(["OWNER", "ADMIN", "MEMBER"]);
    expect(has("VIEWER", "team")).toBe(false);
    for (const role of ROLES) {
      expect(new Set(viewsFor(role)).size).toBe(viewsFor(role).length);
      if (has(role, "security")) expect(capabilities(role).viewSecurityEvents).toBe(true);
      if (has(role, "workspace")) expect(capabilities(role).createTask).toBe(true);
    }
    expect(viewsFor(null)).toEqual(["projects"]);
  });
});
