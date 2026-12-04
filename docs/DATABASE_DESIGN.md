# Database Design

The SQLite prototype and PostgreSQL target share the SQLAlchemy unified entity inventory. The migration creates the explicit domain entities for users/projects/tasks, requirements/context, execution/evaluation/failure/correction, and the simulated insurance pool and ledgers.

Ledger and claim idempotency constraints prevent duplicate settlement entries. Core-to-Pool integration is export-only at the application boundary.
