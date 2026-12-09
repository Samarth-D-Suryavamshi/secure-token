import { expect, test } from "@playwright/test";
import { openPage, Role, seed, signIn } from "./helpers";

const ORDER: Record<Role, string[]> = {
  OWNER: ["Workspace", "Projects", "Team", "Governance", "Insurance"],
  ADMIN: ["Workspace", "Projects", "Team", "Governance", "Insurance"],
  MEMBER: ["Workspace", "Governance", "Projects", "Team", "Insurance"],
  VIEWER: ["Projects", "Workspace", "Governance", "Team", "Insurance"],
};

for (const role of Object.keys(ORDER) as Role[]) {
  test(`${role} sees its own page order and role badge`, async ({ page }) => {
    await signIn(page, role);
    const nav = page.getByRole("navigation", { name: "Pages" }).getByRole("button");
    await expect(nav).toHaveText(ORDER[role]);
    await openPage(page, "Projects");
    await expect(page.getByLabel("Project list")).toContainText(role);
  });
}

test("VIEWER cannot start tasks: the composer is replaced by a read-only notice", async ({ page }) => {
  await signIn(page, "VIEWER");
  await openPage(page, "Workspace");
  await expect(page.getByRole("note")).toContainText("Read-only role");
  await expect(page.getByPlaceholder(/Describe|Ask|task/i)).toHaveCount(0);
});

test("Team page: OWNER manages people and agents, MEMBER only reads", async ({ page, browser }) => {
  await signIn(page, "OWNER");
  await openPage(page, "Team");
  await expect(page.getByRole("button", { name: "Invite" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Create agent" })).toBeVisible();

  const memberContext = await browser.newContext();
  const member = await memberContext.newPage();
  await signIn(member, "MEMBER");
  await openPage(member, "Team");
  await expect(member.getByLabel("Agents")).toBeVisible();
  await expect(member.getByRole("button", { name: "Invite" })).toHaveCount(0);
  await expect(member.getByRole("button", { name: "Create agent" })).toHaveCount(0);
  await memberContext.close();
});

test("Insurance page: only the owner is offered claim filing", async ({ page, browser }) => {
  await signIn(page, "OWNER");
  await openPage(page, "Insurance");
  await expect(page.getByText("As project owner you can consent")).toBeVisible();
  await expect(page.getByText("SIMULATION", { exact: true })).toBeVisible();

  const ctx = await browser.newContext();
  const member = await ctx.newPage();
  await signIn(member, "MEMBER");
  await openPage(member, "Insurance");
  await expect(member.getByText("Claim filing is reserved for the project owner")).toBeVisible();
  await ctx.close();
});

test("server, not the UI, is the enforcement point: a VIEWER's direct API write is refused", async ({ page }) => {
  await signIn(page, "VIEWER");
  const data = seed();
  const status = await page.evaluate(async ({ taskId }) => {
    const csrf = document.cookie.match(/st_csrf=([^;]+)/)?.[1] ?? "";
    const res = await fetch(`/api/v1/tasks/${taskId}/plans/auto`, {
      method: "POST", headers: { "content-type": "application/json", "x-csrf-token": csrf }, body: "{}",
    });
    return res.status;
  }, { taskId: data.task_id });
  expect(status).toBe(403);
});
