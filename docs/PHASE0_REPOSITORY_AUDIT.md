# Phase 0 — Repository Audit and Baseline

Audit date: 2026-12-04

## Repository inventory

Primary areas:

- `src/st_app/` — FastAPI application, SQLAlchemy models, Pydantic schemas, provider adapters, sandbox adapter, and services.
- `src/domain/`, `src/api/` — Earlier standalone task processor and CLI adapter.
- `src/frontend/` — React/TypeScript interface.
- `tests/unit/` and `tests/integration/` — pytest unit and integration tests.
- `migrations/` — Alembic migration environment and one generated revision.
- `contracts/` — execution task JSON contract.
- `scripts/`, `Dockerfile`, `docker-compose.yml` — development startup and container configuration.
- `docs/` — project documentation.

The repository contains Python and Node virtual/dependency directories (`.venv/`, `node_modules/`) and generated build outputs (`dist/`); these should remain ignored and are not source.

## Authoritative source review

Reviewed:

- `ST_Final_PRD_v2.0.docx`
- `ST_Final_System_Architecture_v2.0.docx`
- `ST_Final_Database_Schema_v2.0.docx`
- `ST_Final_SDD_v2.0.docx`
- `ST_Final_UML_Specification_v2.0.docx`
- `ST_Validation_Audit_Report_v2.0.md`

The authoritative baseline requires 11 modules, a modular monolith, PostgreSQL canonical persistence with SQLite compatibility, explicit R0/R1/R2 approval, pre/post snapshots, provider-neutral routing, sandboxed tools, hard evaluation gates, FDQEE, bounded correction, observability, and a read-only simulated pool boundary.

## Verified baseline

- Backend: 28 tests passed.
- Backend coverage: 81.89%.
- Frontend: `npm run build` passed.
- Python dependencies: `pip check` passed.
- Python Ruff: passed.
- Runtime npm audit: 0 vulnerabilities.
- Docker CLI: present.
- Docker daemon: unavailable.
- Frontend ESLint: blocked because no ESLint 9 flat configuration exists.
- Git: repository was initialized but has no commit; `git log -1` was unavailable.

## Database and migration findings

The SQLAlchemy inventory contains 37 ORM classes, including all named Core, telemetry, evaluation, pool, and ledger entities found in the reconciliation inventory. The Alembic revision does not create or alter any tables (`upgrade()` and `downgrade()` are `pass`). In an isolated SQLite database, migration upgrade created only the Alembic version table. Runtime SQLAlchemy `create_all()` currently creates the schema and masks the migration defect.

## Module-wise gaps

### Module 01 — Requirements

Present: task verbatim request field, R1/R2 drafts, basic acceptance criteria, canonical hash, R2 approval.

Missing:

- Ambiguity/omission/contradiction analysis.
- Targeted clarification questions and answer history.
- Stable requirement ID reuse and immutable successor-version API.
- Provenance and fact/assumption separation in API workflows.
- Rejection/edited successor transitions.

### Module 02 — Context

Present: project authorization, repository existence check, file hashing, pre snapshot and item rows.

Missing:

- Git revision/dirty status capture.
- Context state classification.
- Post snapshots/change manifests.
- Baseline health capture.
- Historical reconstruction and memory-conflict precedence.
- Secret-redaction provenance and source/timestamp metadata.

### Module 03 — Recommendations

Missing entirely: APIs, persistence workflows, user disposition capture, and execution binding.

### Module 04 — Routing/Gateway

Present: adapter classes for OpenAI-compatible, Anthropic, Gemini, Ollama, and vLLM; fixed route endpoint; provider missing-key handling.

Missing:

- Capability/context/tool/data-handling suitability checks.
- Availability checks and fallback event persistence.
- Actual cost-transfer policy.
- Model registry and live adapter tests.
- Request/response hash, latency, and timeout/retry accounting.

### Module 05 — Prompting/Orchestration

Missing:

- Durable LangGraph graph and explicit FSM transitions.
- Prompt hierarchy and template/hash persistence.
- Structured tool-call validation.
- Cancellation/crash recovery.
- Retry and token-budget enforcement.

### Module 06 — Coding Agent

Present: Docker probe plus restricted-process fallback.

Missing:

- Controlled tool registry and argument validation.
- Path traversal/symlink protection.
- Workspace mutation/diff/change-manifest endpoints.
- Before/after file hashes.
- Command allowlist and protected-action authorization.
- Docker daemon verification and container egress/execution tests.

### Module 07 — Evaluation

Present: criterion rows, evaluation-run rows, hard gate helper.

Missing:

- Build/test/static/security execution pipeline.
- Semantic/rubric evaluator.
- Criterion/evidence artifact linkage.
- Mandatory/critical truth-table integration tests.
- Final task outcome and evaluation-run separation in a complete lifecycle.

### Module 08 — FDQEE

Only persistence entities are present. Investigation APIs, hypotheses, evidence, rollback comparison, UNKNOWN/INCONCLUSIVE workflows, and human escalation are absent.

### Module 09 — Correction

Only budget fields and persistence entities are present. Repair planning, correction execution, re-evaluation of failed and affected criteria, and regression rollback are absent.

### Module 10 — Observability

Partially modeled but not instrumented. Raw provider usage, append-only event workflow, central/local totals, efficiency metric, reproducible reports, latency, and sandbox resources are missing.

### Module 11 — Insurance Pool

Present: claim idempotency, wallet/pool rows, ledger entries, and settlement endpoint.

Missing:

- Read-only Core evidence export DTO and hash verification.
- Ownership verification against the exported evidence.
- Claim investigation/finding APIs.
- Historical pricing lookup and calculation lines.
- Simulated reversal/audit workflow and pool reserve row locking.

## Frontend audit

The React interface has working project/task/requirement-draft/routing/evaluation/claim screens. Defects and gaps:

- It does not provide requirement approval or snapshot actions.
- It does not display or submit real evaluation evidence.
- It has no workspace diff, coding-agent activity, report, investigation, correction, or settlement-history screens.
- The requirement form hardcodes R2 and one MANDATORY criterion instead of representing extracted requirements.
- Project registration creates or reuses a local user by display name and does not support authentication/workspace ownership robustly.
- Token analytics, execution history, context states, and model routing decisions are not connected.

## Existing defect and blocker list

1. **Blocker:** Alembic migration is empty.
2. **Blocker:** There is no complete R0/R1/R2 clarification and immutable successor workflow.
3. **Blocker:** No end-to-end task lifecycle from model call through patch, evaluation, investigation, correction, and report.
4. **Blocker:** No controlled coding-agent tool registry or mutation audit.
5. **Blocker:** No FDQEE/correction implementation.
6. **Blocker:** No append-only observability/reporting implementation.
7. **Blocker:** Pool evidence export and historical pricing/calculation are absent.
8. **Defect:** `create_all()` is used at application import, masking migration failure.
9. **Defect:** `fixed_route()` ignores the cost/transfer policy rather than implementing a separate experimental policy.
10. **Defect:** Evaluation endpoint accepts arbitrary execution and criterion IDs without verifying approved-criterion membership.
11. **Defect:** Snapshot does not record Git HEAD or dirty status.
12. **Defect:** Snapshot does not capture post-change state or change manifests.
13. **Defect:** Approval request’s `approved_by` is not persisted or validated.
14. **Defect:** Docker fallback is not logged into a persistent execution event.
15. **Defect:** `Dockerfile` is valid as a single-app container, but the sandbox does not use Docker when the daemon is unavailable.
16. **Defect:** Frontend ESLint 9 configuration is missing.
17. **Defect:** No repository commit exists, so code diff and rollback baselines cannot be audited by Git.
18. **Defect:** No authentication/authorization is enforced for project, task, or pool APIs.
19. **Defect:** The pool settlement endpoint does not verify a bounded Core evidence export.
20. **Defect:** The pool models use the default application database and do not enforce a separate export-only boundary in storage.

## Test and coverage gaps

Present test areas include canonical hashing, usage normalization, R2 gating, context snapshot, idempotency, settlement, CLI validation, and missing provider key handling.

Missing required test tiers include:

- Clarification and immutable-version successor tests.
- Context conflict/freshness and symlink/traversal tests.
- Routing suitability/fallback and malformed provider response tests.
- Mandatory/critical truth-table property tests.
- Docker sandbox and mutation rollback tests.
- End-to-end lifecycle and crash recovery tests.
- FDQEE/UNKNOWN/correction budget tests.
- PostgreSQL transaction tests.
- Read-only evidence export and pool reversal tests.
- Frontend Vitest/component tests.
