# Known Limitations

## Phase 0.5 remaining limitations

- Authentication is not implemented; ownership checks use existing project/user relationships and `approved_by` identifiers.
- Pool evidence references are hash checks derived from the current task/approved requirement/pre-snapshot records, not the complete signed bounded export DTO.
- The pool and Core remain in the same SQLite/PostgreSQL database; a physical read-only export boundary is still not implemented.
- Docker isolation remains unverified because the Docker daemon is unavailable.
- PostgreSQL, live providers, and frontend component tests remain unverified.

## Phase 0 verified limitations

- The repository has no usable commit baseline: `git log -1` failed because the initialized repository has no commit.
- The only Alembic revision has `upgrade()` and `downgrade()` implementations of `pass`; on an isolated SQLite database it produced only the Alembic version table, not the application schema.
- Schema creation currently depends on SQLAlchemy `create_all`, so migration and fresh-environment behavior is not reproducible from Alembic alone.
- The Docker CLI exists, but `docker info` confirmed that the Docker Desktop daemon is unavailable; container isolation is unverified.
- Frontend lint is blocked by a missing ESLint 9 flat configuration (`eslint.config.js` or `eslint.config.mjs`).
- Live PostgreSQL, OpenAI, Anthropic, Gemini, Ollama, and vLLM calls are unverified.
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
