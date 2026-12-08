# Known Limitations

## 2026-12-05 verification limitations

- Repository-wide mypy is not yet clean: existing optional-value and SQLAlchemy typing diagnostics remain outside the changed PostgreSQL merge fixes.
- Docker daemon restart recovery and physical container rollback procedures remain to be verified on the deployment host.
- Live external model providers, credentials, and provider-specific usage attribution remain unverified.
- Windows symlink tests remain skipped when the operating environment does not permit symlink creation.

## Phase 0.5 remaining limitations

- Authentication is not implemented; ownership checks use existing project/user relationships and `approved_by` identifiers.
- Pool evidence references are hash checks derived from the current task/approved requirement/pre-snapshot records, not the complete signed bounded export DTO.
- The pool and Core remain in the same PostgreSQL database; a physical read-only export boundary is still not implemented.
- Docker isolation remains unverified because the Docker daemon is unavailable.
- Live providers and frontend component tests remain unverified.

## Phase 0 verified limitations

- The Docker CLI exists, but `docker info` confirmed that the Docker Desktop daemon is unavailable; container isolation is unverified.
- External OpenAI, Anthropic, Gemini, Ollama, and vLLM calls remain unverified.
- Authentication and workspace-level authorization are not implemented as a security boundary.
- The pool and Core records share the application database; no separate read-only evidence export package or physical subsystem boundary exists.
- The 37 ORM model classes are not reconciled against the baseline phrase “33 unified tables”; the inventory is complete only at the implementation level and needs schema reconciliation.
- The frontend provides basic forms, but no approval, snapshot, model-call, mutation, diff, report, investigation, correction, or settlement history workflow is connected end-to-end.

## Explicitly unimplemented or partial areas

- Requirement ambiguity/conflict extraction and clarification-history provenance.
- Recommendation model/version/disposition workflows.
- Capability-aware routing, real fallback logging, and cost-transfer policy.
- Durable LangGraph FSM, prompt assembly/hashing, cancellation, and crash recovery.
- Controlled coding-agent tool registry and mutation/rollback services.
- Deterministic/static/security evaluation pipeline and evidence-artifact persistence.
- FDQEE investigation, causal hypotheses, and rollback verification.
- Correction/re-regression loop.
- Append-only telemetry, efficiency reporting, and central/local resource aggregation.
- Evidence export, historical pricing, pool findings/calculations, reversals, and export-hash verification.

## Phase 1 limitations

- Requirement ambiguity and contradiction analysis are deterministic heuristics, not semantic model analysis.
- Clarification answer submission updates clarification status and linked finding resolution, but it does not perform a full requirement redraft.
- Baseline build/test health remains `NOT_RUN`; it is not executed during snapshot creation.
- Git symlinks are excluded from file snapshots rather than represented as explicit `EXCLUDED` context items.

## Phase 1.1 limitations

- Contradiction and assumption detection remain deterministic heuristic checks, not semantic analysis.
- Symlink exclusion support is implemented, but symlink creation was skipped on this Windows environment.
- Build/test health remains `NOT_RUN`; baseline health is not executed during snapshot capture.

## Phase 2 limitations

- Docker daemon isolation is not verified in this sandbox.
- Restricted-process execution remains less isolated and is explicitly labeled.
- Command allowlisting is limited to configured Python, pytest, Ruff, Git, npm, and Node executables.
- Patch application supports exact text-hunk replacement rather than parsing arbitrary external unified-diff formats.
- Symlink replacement/time-of-check edge cases remain platform-dependent.

## 2026-12-09 — Spec 16 Pool and spec 02 UI

- The Pool is a simulation by design. No real payment, insurance or legal integration exists, nor will one.
- Hard deletion of 365-day metadata is not performed, because append-only history tables block it (DEV-POOL-04).
- Outbox and settlement workers run as CLI loops. No supervisor such as systemd or a container restart policy is provided or verified.
- Rate limiting is per process and in memory. A multi-instance deployment needs a shared limiter.
- Real network delivery to a remote provider host is not verified; end-to-end tests use an in-process signed transport.
- The provider portal has no automated browser (E2E UI) tests. Frontend checks are type-check, lint, unit tests and the production build.
- Provider policy drafting takes raw JSON. Thresholds are validated server-side, but there is no form editor.
- "Authentication is not implemented" above is superseded: spec 02 sessions, RBAC and invitations are implemented.

## 2026-12-09 closeout limitations

- **Token-reduction claim unproven.** The frozen benchmark suite, its 3-repetition protocol and its acceptance checks are implemented and unit-tested with synthetic results. No real baseline-vs-optimized run against live providers has been executed.
- Live providers (OpenAI, Anthropic, Gemini, Ollama, vLLM) remain unverified. The worker's agent loop is tested with a stubbed gateway.
- Docker isolation remains unverified (restricted-process fallback only).
- There are no browser E2E tests for the governance drawer, identity UI or provider portal.
- Ruff reports pre-existing findings in older modules (`bootstrap.py`, parts of `main.py`, `core_pool.py`). Modules added for specs 03, 05–10 and 12 lint clean.
- See DEV-ART-01/02, DEV-SNAP-01 and DEV-REV-01/02 in DISCREPANCY_REGISTER.md.
