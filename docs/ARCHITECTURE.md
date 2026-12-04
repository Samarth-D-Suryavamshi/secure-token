# Architecture

The platform uses a local-first modular monolith.

- FastAPI application API bridge
- SQLAlchemy persistence and SQLite local adapter
- PostgreSQL-compatible models and migrations
- Hexagonal provider, routing, and sandbox ports
- Explicit R0/R1/R2 requirement gate
- SHA-256 context and requirement hashing
- Docker or restricted-process sandbox selection
- Deterministic mandatory/critical evaluation gate
- Read-only simulated pool boundary

The pool subsystem never edits Core workflow outcomes.
