# Decisions

- SQLite is the verified local prototype database.
- PostgreSQL remains the canonical migration target.
- Docker is the preferred sandbox; restricted process is a documented fallback.
- Experimental routing and compensation parameters are configurable and not validated.
- The pool is always marked simulated and cannot mutate Core task outcomes.

## Phase 0.5 decisions

- SQLAlchemy `create_all()` is removed from application startup; Alembic is the schema authority.
- Development startup applies migrations explicitly before Uvicorn starts.
- Runtime startup verifies migrated tables and fails clearly if required tables or Alembic state are missing.
- Existing owner IDs provide the available relationship authorization boundary; no fake authentication provider is introduced.
- Pool settlement requires a 64-character evidence hash tied to the task, approved R2 requirement, and pre snapshot.

## Phase 1 decisions

- Stable requirement identity and immutable version identity are separate entities.
- Readiness is computed from unresolved findings and open clarification questions.
- Any modification to an approved or rejected version requires a new PENDING successor.
- Context classifications require a persisted reason and provenance.
- Post snapshots compare root manifests and represent deleted files explicitly.
- Historical memory conflicts are rejected from active precedence when they contradict an approved R2 requirement.

## Phase 1.1 decisions

- Contradiction and assumption detection is heuristic and explicitly documented.
- A resolved fact finding does not create an open clarification question.
- Snapshot and evidence lookup selects the newest approved R2 requirement version.
- Superseded: files with secret assignment patterns are flagged, and their real bytes are hashed so changes stay detectable.
- Symlinks are represented as EXCLUDED context entries rather than silently omitted.
