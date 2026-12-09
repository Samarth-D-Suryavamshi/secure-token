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

## 2026-12-09 — specs 05, 06, 07, 10, 12

- **D-SNAP-01** Only an `APPROVED` PRE snapshot authorizes harness planning and retrieval. It must also be current: its bound requirement is still the latest approved one and its manifest still hashes to its recorded `manifest_hash`. Approval names the exact root hash and re-captures the workspace; any byte change makes the snapshot `STALE`. Legacy snapshots are migrated as `CAPTURED`, so none authorizes execution until an owner approves it.
- **D-SNAP-02** Snapshot content is immutable (DB trigger). An approved snapshot can only become `STALE` or `CORRUPT`, never reopen.
- **D-REV-01** Review decisions are append-only rows bound to `(object_type, object_id, object_hash)`. Each carries a per-object sequence. The caller submits the sequence it saw, so the first commit wins and the second gets `STALE_REVIEW_STATE`.
- **D-REV-02** Accepting a plan task goes through `review.decide()`. The merge runs in the same transaction, before the decision row is inserted, so the row is never updated afterwards. The older harness review route now requires `object_hash` and `expected_sequence`.
- **D-REV-03** `WAIVE` is OWNER/ADMIN only and needs a reason, a scope and an expiry of at most 90 days. It is refused for MANDATORY/CRITICAL ACs and for the AUTH, AUTHORIZATION, SECRET_HANDLING, SNAPSHOT_INTEGRITY, DETERMINISTIC_SAFETY, TENANT_ISOLATION and SECURITY classes.
- **D-ART-01 (ART-01/04)** Artifact selection is a deterministic classifier with a fixed matrix (`artifacts.select_artifacts`). Explicit structured flags win over keyword hints. No model decides whether a document is needed. Generation uses deterministic templates over the accepted contract (ART-04), so artifacts record 0 central tokens. A section with no source is marked `UNRESOLVED`; nothing is invented.
- **D-ART-02 (ART-02)** The canonical artifact format is Markdown.
- **D-ART-03 (ART-03)** ADR, DATA_CONTRACT and SECURITY_DECISION need OWNER/ADMIN acceptance; other artifacts need any writer. SECURITY_DECISION, API_CONTRACT, DATA_CONTRACT and TEST_PLAN are mandatory when selected (DB check).
- **D-ART-04 (ART-05)** Staleness is scoped per artifact type through a source fingerprint over the contract fields that type reads. Section-level reuse is not implemented; the whole artifact is regenerated as a new version.
- **D-ART-05** `harness.create_plan` requires an accepted manifest for the current requirement, with every selected artifact accepted and not stale.
- **D-QUAL-01** The semantic judge is advisory and can never PASS a MANDATORY/CRITICAL criterion. Corrections are capped at 2 per lineage and stop when the same failure signature repeats.
- **D-UI-01** The governance drawer reuses existing CSS classes only, with no new styles. Every view distinguishes LOADING, EMPTY, READY, FORBIDDEN, NOT_FOUND and ERROR. Missing usage is displayed as MISSING, never as zero.
- **D-PLAN-01** The auto-planner (`planner.py`) picks DEBUG or BUILD deterministically: an explicit `task_category` wins over keyword hints. DEBUG is discover (read-only) → fix (localized write paths) → verify. BUILD is research → design → one implementation task per module → tests → verify. A model may propose modules and write paths. The proposal is input only: paths are normalized, the DAG, budget, artifact and baseline gates decide, and an invalid proposal falls back to the template with the rejection reasons returned.
- **D-PLAN-02** DEBUG localization: explicit spec paths win. Otherwise the planner scores snapshot source files by identifiers from the request found in their content, plus path words. A zero-score file is never chosen while any file scores.
- **D-PLAN-03** BUILD module tasks verify with a read-only import (`python -B -c "import …"`) because the sandbox mounts the workspace read-only. A compile check is not evidence for an acceptance criterion, so module tasks carry no criteria; the tests and verify tasks do.
- **D-AGENT-01** Within one run, the agent sees bounded, secret-redacted tool output on its next step. Persisted audit and events still hold hashes only. Findings reach dependent tasks only through hash-checked handoffs; a failed handoff is recorded as `HANDOFF_FAILED`.
- **D-AGENT-02** `create_file` may create missing parent directories, but only after the target resolves inside the workspace, and never under `.git` or excluded directories.
- **D-AGENT-03** `ST_AGENT_MODEL` pins agent calls to an operator-chosen model (`PINNED_BY_CONFIG`). Grants (now including model class, checked against the routed locality on every call), budgets and preflight still apply.
- **D-UI-02** Pages are switched from the sidebar (Workspace, Projects, Team, Governance, Insurance) and ordered per role. `rbac.capabilities(role)` is the one map of which actions the UI offers. It mirrors the server guards; the server remains the enforcement point.
- **D-UI-03** Privileged actions answered `REAUTHENTICATION_REQUIRED` open a step-up prompt and are retried once. MFA enrollment is in Settings. `ST_REAUTH_WINDOW_SECONDS` can only shorten the 5-minute window.
