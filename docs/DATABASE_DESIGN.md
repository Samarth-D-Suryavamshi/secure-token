# Database Design

PostgreSQL is the only supported database, using the SQLAlchemy unified entity inventory. Alembic migrations create the explicit domain entities for users/projects/tasks, requirements/context, execution/evaluation/failure/correction, and the simulated insurance pool and ledgers.

Ledger and claim idempotency constraints prevent duplicate settlement entries. Core-to-Pool integration is export-only at the application boundary.

## PostgreSQL operational behavior

- Database connections use `pool_pre_ping`, bounded pool size/overflow, connect timeout, and optional PostgreSQL statement timeout configuration.
- Commit retries are bounded and only retry transient serialization, deadlock, connection, and legacy SQLite lock failures.
- Failed database sessions roll back before being closed or reused.
- Alembic head `aa12c34d5678` preserves the requirements post-snapshot workflow while allowing post-snapshot records without a requirements-review handoff.

## Phase 1 additions

- `requirement_finding` persists ambiguity, missing information, contradictions, assumptions, incomplete criteria, and missing technical constraints.
- `clarification_question` and `clarification_answer` preserve clarification history.
- `requirement_transition` records clarification, edit, rejection, approval, and successor events.
- `requirement.status`, readiness fields, rejection metadata, and `supersedes_version_id` separate identity from version state.
- `project_context_item` and `context_snapshot_item` persist classifications, provenance, revisions, redaction, and reasons.
- `project_snapshot` persists Git HEAD and dirty state.
- `change_manifest_entry` persists added, modified, deleted, and unchanged file hashes.
- `memory_entry` persists conflicts and rejects historical context that contradicts approved requirements.
