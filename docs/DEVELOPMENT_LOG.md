# Development Log

## 2026-12-05

### PostgreSQL and Merge Stabilization

- Applied PostgreSQL-compatible database configuration with pooled connections, pre-ping checks, connect timeout, and statement timeout support.
- Added bounded SQLAlchemy commit retry handling for transient PostgreSQL serialization, deadlock, connection, and SQLite legacy lock failures.
- Added migration `aa12c34d5678_allow_post_snapshot_without_handoff` to make `requirement_post_snapshot.handoff_id` nullable while preserving foreign-key integrity.
- Fixed legacy and requirements-review workflows so post-change snapshots remain valid without a handoff.
- Fixed settlement amount validation and idempotent settlement behavior.
- Restored the public Git clone invocation expected by repository review tests.
- Updated dependencies and verification documentation.
- Backend verification: 109 passed, 2 symlink tests skipped.
- Frontend verification: production build passed, ESLint passed, and 8 Vitest tests passed.
- PostgreSQL Alembic head: `aa12c34d5678`.

## 2026-12-04

### Phase 0 — Repository Audit and Baseline

- Reviewed the complete repository structure and all six authoritative project documents.
- Ran 28 backend tests: passed.
- Measured backend coverage: 81.89%.
- Ran the frontend production build: passed.
- Ran Ruff: passed.
- Ran `pip check`: passed.
- Confirmed Docker CLI presence but unavailable Docker daemon.
- Confirmed frontend lint is blocked by missing ESLint 9 flat configuration.
- Confirmed the Alembic revision is empty and isolated migration upgrade creates no application tables.
- Updated module status, known limitations, and repository audit report under `docs/`.
- Made no implementation changes during this phase.

### Phase 0.5 — Foundation Stabilization

- Initial verified Git baseline commit: `98256992dc5be776daff37462e8293a68625fd40`.
- Initial Alembic migration revision: `4fdcc6bba1d7_create_complete_secure_token_schema`.
- Replaced the empty migration with metadata-driven creation and deletion of all 37 ORM tables.
- Removed import-time `create_all()` behavior and added explicit migration startup verification.
- Added R2 approval persistence for `approved_by_user_id`, ownership checks, evaluation execution/criterion relationship checks, and pool evidence-hash verification.
- Added ESLint 9 flat configuration.
- Verified migration upgrade/downgrade/re-upgrade in an integration test.
- Backend baseline: 35 tests passed with 80.48% coverage.
- Frontend build passed; ESLint passed with 9 Fast Refresh/export warnings and no errors.
- Ruff and `pip check` passed.

### Phase 1 — Requirements and Context Completion

- Added requirement findings, clarification questions/answers, immutable successor lineage, rejection transitions, and reproducibility from findings.
- Added all six context classifications with provenance and evidence-backed reasons.
- Added Git HEAD/dirty capture and pre/post file manifests, including deleted files.
- Added memory conflict and approved-requirement precedence reconstruction.
- Phase 1 implementation commit: `246527f764c2847a5874db0035484224f2fc847e`.
- Added migration revision `a87b8a2662f2_complete_modules_01_and_02`.

### Phase 1.1 — Acceptance Gap Remediation

- Added readiness, approval metadata, lineage, real-hash manifest, provenance, and historical precedence tests.
- Fixed latest approved requirement selection for snapshots and evidence.
- Added regex secret redaction and explicit symlink EXCLUDED handling.
- Phase 1.1 full suite: 56 passed, 1 skipped, 82.20% coverage.
- Phase 1.1 implementation commit: `774fee02c1582e27feb9f1749b888f36bb3edb9f`.

### Phase 2 — Controlled Coding Agent

- Added a centralized nine-tool registry with Pydantic argument schemas.
- Added workspace-root, traversal, absolute-path, and symlink protections.
- Added create, modify, apply-patch, read, list, search, diff, command, and test tools.
- Added command allowlisting, timeout handling, output limits, and isolation labels.
- Added tool operation and mutation audit persistence.
- Added tool registry, execution, and audit APIs plus frontend visibility.
- Added migration `b6d4a8c2e901_phase2_tool_registry` (idempotent upgrade and batch downgrade preserving `ck_change_manifest_entry_change_type`).
- Upgraded the local database to `b6d4a8c2e901 (head)` and verified `change_manifest_entry` columns and constraints.
- Resolved all Ruff errors, expanded Module 06 unit/integration tests, and verified 66 passed, 2 skipped, 81.05% coverage.
- Redesigned frontend into a single-screen Google Gemini-style Copilot interface with top-right Settings and Insurance Claim icon drawers.

- Reconciled v2.0 source documents and recorded discrepancies.
- Added FastAPI/SQLAlchemy backend and 37 explicitly named database models.
- Generated and applied the Alembic migration.
- Added R2 requirement approval and project snapshot gates.
- Added provider-neutral adapters and Docker/restricted sandbox selection.
- Added mandatory/critical evaluation gating and simulated pool idempotency.
- Added React workspace, task, requirement, routing, evaluation, claim, and settings screens.
- Added 28 passing backend tests and a passing frontend production build.
