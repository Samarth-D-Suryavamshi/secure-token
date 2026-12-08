# Decisions

- PostgreSQL is the only supported application and test database.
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

## Spec 16 (Insurance Pool) decisions — 2026-12-09

- **D-POOL-01** Pool tenancy uses PostgreSQL RLS with `FORCE` on all 30 provider tables. Every transaction runs `SET LOCAL ROLE st_pool_rls` (NOLOGIN, NOBYPASSRLS, NOINHERIT) and sets `app.provider_org_id` transaction-locally. When no tenant is set, the policy matches no rows: it fails closed.
- **D-POOL-02** Two narrow non-tenant policy modes exist. `app.provider_auth_lookup` allows SELECT on user, credential and session only, to resolve a login. `app.provider_discovery` allows SELECT on organization only, for workers. Neither grants writes.
- **D-POOL-03** Claim routing is a pure function (`pool/rules.py`): score, gates, reserve ratio and quorum. No LLM call exists on any approval, settlement or authorization path.
- **D-POOL-04** Settlement is all-or-nothing under the lock order claim → reserve → ledger. Deterministic idempotency keys make a duplicate settle a no-op.
- **D-POOL-05** Core and provider trust only signatures: Ed25519 over canonical JSON in both directions. Callbacks are deduplicated by event id, and projections only advance on a higher `state_version`.
- **D-POOL-06** Claimant binding uses `sha256(claim_token)` inside the signed export. The raw token is returned once and never stored.
- **D-POOL-07** The legacy in-Core claim engine is retired. Its mutations return 410 and point to `/api/provider/v1`. Its read-only history remains.
