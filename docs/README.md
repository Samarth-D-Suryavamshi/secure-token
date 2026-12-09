# Secure Token documentation

Start here. These documents describe the system **as it is built today** (December 2026). They are written for
someone who has never seen the project: read them in the order below and you will know what the product does, how
it is designed, what data it collects and where that data lives, how requests and model calls are routed, how the
agents work, and how to run, test and operate it.

The original design specifications (17 chapters, `00`–`16`) live in [`../st-specs`](../st-specs). The docs here
explain how those specs were implemented and where the implementation differs; [STATUS.md](STATUS.md) maps every
spec to its state.

## Reading order

| # | Document | Read it to learn |
|---|---|---|
| 1 | [OVERVIEW.md](OVERVIEW.md) | What Secure Token is, the problem it solves, who uses it, the core ideas |
| 2 | [GETTING_STARTED.md](GETTING_STARTED.md) | Install, start, sign in with the demo users, run your first task |
| 3 | [ARCHITECTURE.md](ARCHITECTURE.md) | The parts of the system, the processes that run, and how they talk |
| 4 | [WORKFLOW.md](WORKFLOW.md) | The full life of a request: chat or task, review, snapshot, documents, plan, agents, verification, review, merge |
| 5 | [AGENTS.md](AGENTS.md) | The eight agent roles, how the harness picks them, their tools, shared memory and the code index |
| 5a | [HARNESS.md](HARNESS.md) | How agent work runs: queue, leases, workspaces, locks, budgets, the agent loop, verification, merge, recovery |
| 6 | [MODEL_ROUTING.md](MODEL_ROUTING.md) | How the model is chosen (gates, then the score formula with a worked example), data classes, budgets, token accounting, research |
| 6a | [CONTEXT.md](CONTEXT.md) | How project knowledge is stored and how each context packet is retrieved, ranked and budgeted for low token use |
| 7 | [DATA.md](DATA.md) | Every kind of data collected, where it is stored, how it is versioned, retained and protected; the table catalogue |
| 8 | [SECURITY.md](SECURITY.md) | Sign-in, sessions, MFA/TOTP, email, roles and permissions, sandboxing, secrets, audit |
| 9 | [INSURANCE.md](INSURANCE.md) | The simulated Insurance Pool: why it exists, claims, provider roles, signatures, settlement |
| 10 | [UI_GUIDE.md](UI_GUIDE.md) | What each role sees in the web app, page by page |
| 11 | [API_REFERENCE.md](API_REFERENCE.md) | Every HTTP endpoint, grouped by area |
| 12 | [CONFIGURATION.md](CONFIGURATION.md) | Every environment variable and what it changes |
| 13 | [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) | Where each piece of code lives |
| 14 | [TESTING.md](TESTING.md) | How the system is tested and how to run the checks |
| 15 | [STATUS.md](STATUS.md) | Spec-by-spec status, known limitations and deliberate deviations |
| — | [DECISIONS.md](DECISIONS.md) | The design decisions (ADRs) and why they were made |
| — | [POOL_OPERATIONS.md](POOL_OPERATIONS.md) | Runbook for operating the simulated Pool |
| — | [USERS_INFO.md](USERS_INFO.md) | Demo accounts, passwords, projects, tasks and claims (development only) |

## Glossary

| Term | Meaning |
|---|---|
| **Core** | The main Secure Token application: projects, tasks, requirements, agents, governance. |
| **Pool / Provider** | The separate, simulated insurance provider that adjudicates claims about failed tasks. It shares the database server but is isolated by row-level security. |
| **Project** | A team workspace bound to one code repository (a local folder or a cloned public Git repository). |
| **Task** | One user request inside a project ("fix the login timeout", "add RBAC"). |
| **Requirement version** | An immutable, hashed statement of what the task must do, with acceptance criteria. Each edit creates a new version. |
| **R0 / R1 / R2** | Readiness of a requirement: R0 not ready, R1 open questions remain, R2 ready to approve. Only an approved R2 version can drive work. |
| **Acceptance criterion (AC)** | A checkable condition of the requirement, marked MANDATORY, CRITICAL or optional. |
| **Snapshot (PRE / POST)** | A hashed manifest of every file in the repository, taken before (PRE) and after (POST) the work. An approved PRE snapshot is required before agents run. |
| **Artifact** | A generated document (PRD, architecture, SDD, API contract, test plan...) selected only when the requirement needs it. |
| **Plan / plan task** | A dependency graph (DAG) of steps the agents execute; each step is a plan task with a role, tools, write paths and a budget. |
| **Harness** | The durable execution engine: queue, leases, state machine, budgets, locks, merges. |
| **Worker** | A background process that claims ready plan tasks and runs them. |
| **Agent / agent run** | An AI worker of a given role, executing one plan task under a grant. |
| **Grant** | Least-privilege permission for an agent: which tools, which paths, how many calls and tokens, for how long. |
| **Gateway** | The single module through which every model call passes: routing, retries, metering, attribution. |
| **Data class** | How sensitive a piece of data is: PUBLIC, PROJECT_SHARED, TASK_RESTRICTED, SENSITIVE. Decides whether it may leave the machine. |
| **TOTP** | Time-based one-time password: the 6-digit code from an authenticator app, used as the second sign-in factor (MFA). |
| **Step-up** | Re-entering your password (and TOTP) before a privileged action such as inviting an admin. |
| **RLS** | PostgreSQL row-level security; used to keep provider tenants apart. |
