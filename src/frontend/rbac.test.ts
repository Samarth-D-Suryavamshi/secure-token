import { describe, expect, it } from "vitest";
import { capabilities, pagesFor, Role } from "./rbac";

const ROLES: Role[] = ["OWNER", "ADMIN", "MEMBER", "VIEWER"];

// Mirrors the server guards: OWNER/ADMIN for waivers, snapshot approval, corrections and agent grants;
// OWNER only for claims and ADMIN invitations; WRITERS (not VIEWER) for tasks, plans, artifacts and review.
const MATRIX: Record<string, Role[]> = {
  createTask: ["OWNER", "ADMIN", "MEMBER"],
  connectRepository: ["OWNER", "ADMIN"],
  manageTeam: ["OWNER", "ADMIN"],
  inviteAdmin: ["OWNER"],
  manageAgents: ["OWNER", "ADMIN"],
  viewAgents: ["OWNER", "ADMIN", "MEMBER"],
  approveSnapshot: ["OWNER", "ADMIN"],
  waiveArtifact: ["OWNER", "ADMIN"],
  acceptArtifact: ["OWNER", "ADMIN", "MEMBER"],
  createPlan: ["OWNER", "ADMIN", "MEMBER"],
  review: ["OWNER", "ADMIN", "MEMBER"],
  approveCorrection: ["OWNER", "ADMIN"],
  fileClaim: ["OWNER"],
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

  it("orders pages by each role's working order and always includes every page for members", () => {
    expect(pagesFor("OWNER")[0]).toBe("workspace");
    expect(pagesFor("MEMBER")[1]).toBe("governance");
    expect(pagesFor("VIEWER")[0]).toBe("projects");
    for (const role of ROLES) expect(new Set(pagesFor(role)).size).toBe(5);
    expect(pagesFor(null)).toEqual(["projects", "workspace"]);
  });
});
