# Discrepancy Register

| ID | Sources | Issue | Impact | Resolution |
|---|---|---|---|---|
| ADR-001 | Database Schema v2.0 §Schema Domains, Domain Area table | The document alternately describes 33 unified tables and lists 37 named entities in the reconciliation inventory. | The implementation may appear incomplete if every list entry is not represented. | Implement every explicitly named entity; record the reconciliation as complete and retain named table inventory. |
| ADR-002 | Architecture v0.1/v2.0 and Pasted Master Directive | Docker, PostgreSQL, FastAPI, LangGraph, React, and PostgreSQL-specific execution are required, but no production credentials are supplied. | External provider calls and production infrastructure cannot be verified locally. | Use PostgreSQL persistence, restricted-process fallback, mock/provider-neutral interfaces, and environment-configured provider credentials. |
| ADR-003 | Pasted directive and SDD | Experimental routing and compensation formulas are open research decisions. | Premature hardcoding would imply scientific validation. | Keep policies/configuration versioned and clearly label them experimental. |

| DEV-POOL-01 | Child 16 vs child 13 naming | Child 16 calls the tables `claim` / `appeal`, but those names already exist in the Core schema (legacy). | A name collision would break migrations. | Provider tables are named `pool_claim` / `pool_claim_appeal`; semantics follow child 16. |
| DEV-POOL-02 | Child 16 vs existing code | The legacy in-Core claim/insurance engine contradicts child 16: it ran in the same tenant and used LLM-assisted decisions. | Two adjudication paths would exist. | The legacy mutations are retired (410). Each replaced test is mapped in `tests/integration/test_legacy_insurance_retired.py`. |
| DEV-POOL-03 | Child 16 export lifetime | The spec does not fix an export TTL. | An unbounded validity window. | 48h TTL alongside the 24h claim window; recorded as a configurable default. |
| DEV-POOL-04 | Child 16 retention (365-day metadata deletion) | Transition, decision, ledger and audit tables are append-only, enforced by triggers. | Hard deletion would break ledger and audit integrity. | Evidence payloads are purged at 90 days (implemented and tested). Metadata is retained; see KNOWN_LIMITATIONS. |
