# The harness: how agent work actually runs

The **harness** is the part of Secure Token that runs agents safely. It turns an approved plan into steps, gives
each step to one agent, limits what that agent may touch, records everything it does, checks the result, and puts
the change into your repository. Agents never run "loose": every file write, command and model call goes through
the harness. The code is in `harness.py` (rules and state), `worker.py` (the loop that runs steps), `agents.py`
(roles and grants), `quality.py` (review and evaluation) and `git_ops.py` (branches and commits).

## The pieces

| Piece | What it is | Where |
|---|---|---|
| **Plan** | The approved list of steps for a task, built from the spec. Each step has a role, an objective, allowed tools, write paths and dependencies | `execution_plan`, `plan_task` |
| **Queue** | Steps in state READY, ordered by plan and position. Workers take the next ready step | `plan_task.state` |
| **Worker** | A process (`python -m st_app.worker`) that claims steps and runs them. You can run several | `worker.py` |
| **Lease** | A claim on a step that lasts 60 s and is renewed by a heartbeat every 20 s (10 s between steps). If a worker dies, the lease expires and the step is recovered | `plan_task.lease_*` |
| **Agent** | A registered identity with a role (implementer, tester, reviewer, …) and a **grant** listing its tools, paths and model class | `agent_identity`, `agent_grant` |
| **Workspace** | A private copy of the repository for that step. The agent edits the copy, never your files directly | `.st_workspaces/`, `task_workspace` |
| **Locks** | Each write path is locked for the step (10-minute lease) with a **fencing token**, so two agents never write the same file | `resource_lock` |
| **Budget** | Limits per step: 30,000 central tokens, 15,000 local tokens, 20 model calls, 100 tool calls, 30 minutes. 20% is held back for evaluation, diagnosis and correction | columns on `execution_plan` and `plan_task` |
| **Events** | Every state change, tool call and agent step, with evidence | `task_event`, `tool_operation_audit` |

## A step, from start to finish

```
READY ─claim─▶ CLAIMED ─▶ RUNNING ─▶ VERIFYING ─▶ REVIEW_REQUIRED ─▶ SUCCEEDED ─▶ merged + committed
                              │            │               │
                              ├─▶ WAITING_INPUT (needs you) ├─▶ RETRY_WAIT (another attempt)
                              ├─▶ BLOCKED (missing grant, lock, approval)
                              ├─▶ BUDGET_EXHAUSTED          └─▶ FAILED
                              └─▶ RECOVERY_REQUIRED (worker lost its lease)
```

1. **Claim.** A worker takes the next READY step whose dependencies have succeeded. It records a lease and starts
   an `agent_run` for the agent that owns the step.
2. **Context.** The worker builds the step's context packet once (see [CONTEXT.md](CONTEXT.md)) and locks the step's
   write paths.
3. **Agent loop** (at most 6 rounds per attempt):
   - The model gets the packet, the objective, its tools and their arguments, its write paths, findings handed over
     by earlier steps, and the last tool results.
   - It answers with JSON: a list of actions (`{"tool", "arguments"}`), a short summary and `done`.
   - The harness runs each action **through the grant**: unknown tools, paths outside the write scope, commands not
     on the allowlist, secrets and network access are refused. Refusals are recorded and sent back to the model,
     never silently retried.
   - Each round is saved as an `AGENT_STEP` event: the summary, each action's tool and target, its status and a
     redacted one-line result. That is what the **live agent feed** in the workspace shows.
   - Between rounds the worker checks for cancellation and renews its lease. The database lock is released before
     each model call, so a slow local model never blocks other work.
4. **Verify.** When the agent says it is done, the harness runs the step's checks in the workspace (tests, lint,
   build: whatever the plan named), with a time limit and no network.
5. **Review and evaluate.** Each acceptance criterion is evaluated as PASS, FAIL or REVIEW. Changes outside the
   write scope fail the step. A reviewer agent (or you) can approve or ask for changes. The result also updates
   the routing quality score of the models used (see [MODEL_ROUTING.md](MODEL_ROUTING.md)).
6. **Merge.** Approved changes are applied from the workspace to your repository, provided the files still match
   what the step started from (stale changes are refused). They are committed on a branch named `st/task-<id>`
   with a message naming the task and step. Nothing is pushed. If you have uncommitted work, the harness commits
   on your current branch instead of switching.
7. **Next.** Steps that depended on this one become READY. When every step has succeeded, the task completes and a
   POST snapshot is taken.

## Safety rules the harness enforces

- **Least privilege.** An agent may only use the tools in its grant, write only its step's paths, and use only the
  model class its grant allows (for example local-only).
- **No silent retries.** A refused action is evidence. An attempt that fails goes to RETRY_WAIT with its reason,
  and the number of attempts is limited.
- **Fencing.** Every write carries the lock's fencing token. If a lease expired and another worker took over, the
  old worker's writes are rejected.
- **Crash recovery.** A step whose lease expired is moved to RECOVERY_REQUIRED, its locks are released, and it is
  re-queued or failed with the evidence kept. Model calls are recorded before they are sent, so a crash never loses
  a paid call.
- **Budgets.** Tokens are reserved before a call and settled with the provider's real count afterwards. A step that
  runs out stops as BUDGET_EXHAUSTED instead of overspending.
- **Approvals.** Nothing runs without an approved requirement and an approved PRE snapshot. Write steps
  (IMPLEMENTER) need the plan to be approved too.

## Asking one agent directly

In the workspace you can type `@agent:REVIEWER check the error handling in checkout` (or another role). This
creates a one-step plan for that role on the active task, and the result streams into the agent feed. Read-only
roles can run once the PRE snapshot is approved; an IMPLEMENTER needs @-tagged files to know what it may change.
`/tool read_file {"path": "README.md"}` runs a single tool under the same grant rules. `/help` lists the commands.

## Where to look when something stops

| You see | Meaning | What to do |
|---|---|---|
| BLOCKED · AGENT_GRANT_MISSING | No active grant for the step's agent | Owner/admin: Agents > grant the role |
| BLOCKED · a lock reason | Another step holds the file | Wait, or cancel the other step |
| WAITING_INPUT | The agent needs an answer | Answer in the task |
| RECOVERY_REQUIRED | A worker stopped mid-step | It is re-queued automatically; check that a worker is running |
| BUDGET_EXHAUSTED | The step used its budget | Approve a larger budget or narrow the step |
| FAILED | Checks or evaluation failed after the allowed attempts | Read the feed and the evaluation; give feedback or file a claim |
