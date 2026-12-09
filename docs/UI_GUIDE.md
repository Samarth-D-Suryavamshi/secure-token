# UI guide

The web app (`src/frontend/`) gives each project role its own console: its own name, home page, navigation and
actions. Pages have their own address (`/p/<project>/<page>`), so links and refreshes keep your place. A
Light/Dark switch is in the top bar. The UI only shapes what is offered; the server enforces every permission.

## Consoles by role

| Role | Console | Navigation |
|---|---|---|
| OWNER | Organization console | Overview · Work: Agent workspace, Task board, Approvals · Organization: Projects, Team & roles, Agents · Governance: Usage & spend, Security, Feedback, Insurance |
| ADMIN | Operations console | Overview · Delivery: Task board, Approvals queue, Agent workspace · People: Team, Agents · Oversight: Usage, Security, Feedback, Insurance, Projects |
| MEMBER | My work | Agent workspace, Home · My work: My tasks, Reviews & plans, My usage, My feedback · Project: Team directory, Agents, Projects |
| VIEWER | Reports | Overview · Reports: Tasks, Artifacts & snapshots, Usage, My feedback, Projects (read-only: no composer or action buttons, but can mark output "Not satisfied") |
| No project | — | Projects only |

## Sidebar

- **Project switcher**: every project you belong to with your role in each; search appears with more than 5.
- **Recent tasks**: a collapsible list with a count.

## Pages

| Page | What you do there |
|---|---|
| Overview / Home | Stat cards for tasks, usage, team and agents; each card opens its detail page. |
| Agent workspace | Chat with the platform. Questions get chat replies; work requests start a task and show the spec for its kind (fix spec, change spec or full requirement) with a kind badge, located code, impact and the agent workflow, then questions, approval, documents and handoff. The **agent activity** panel above the chat shows live progress: each agent step's thinking summary, tool calls, verification and merge. The composer has 📎 Attach, `@` file autocomplete, `/help`, `/tool` and `@agent:ROLE`. Every reply, spec and agent step has **👎 Not satisfied**. |
| Task board | All tasks by state. |
| Approvals | Queue of items awaiting a decision (snapshots, artifacts, plan-task reviews); the lane cards filter the queue. The workflow panel per task shows snapshots (approve/reject the newest only), the artifact manifest, plans with live step states, review packets, repository changes (files, `st/task-<id>` branch and commit), evaluations and failures. |
| Projects | Create a project (anyone signed in; you become its owner), optionally with a local path or a public Git URL to clone. |
| Team & roles | Add people by email (existing accounts join at once; others get an invitation with delivery status, a copyable link and Resend), change roles, remove, transfer ownership (owner). Members see a directory. |
| Agents | The project's agent roster, grants and metrics. |
| Usage & spend | Reported tokens (input/output) and calls; coverage card for calls without reported usage; tabs by task, stage and model; click a task to see its individual calls. |
| Security | Security events filterable by outcome; click a row for details. |
| Feedback | "Not satisfied" reports. Owners and admins see all and mark each accepted, fixed or rejected; others see their own. Stat cards filter by status. |
| Insurance | Provider connection; filing (owners and admins): task picker, auto-captured details, reason, claim type, evidence choices, "Preview what will be sent", sign and send. A claims table with status, approved and settled credits; click a claim for what was sent and its history. |

## Prompts you may see

- **Re-authenticate**: password (and code) before a privileged action.
- **Set up two-factor sign-in**: QR code and code entry, shown the first time a privileged action needs MFA.
- **Forgot password / reset**: on the sign-in screen; links from emails prefill the form.

## Provider portal (`/provider`)

A separate sign-in for insurance-provider staff. A user with several roles gets a **Working as** switcher; each role
has its own workspace: Claimant, Review desk, Senior review desk, Policy studio, Policy approvals, Pool
administration, Organization and Audit. Each workspace opens with **Your responsibilities**: what the role is
responsible for, what it can do and what it may never do. The claims table shows type, status, approved and settled
credits; a claim's detail shows the claimant's reason, the evidence sent, decisions, the token calculation and the
ledger entries. See [INSURANCE.md](INSURANCE.md).
