# Discrepancy Register

| ID | Sources | Issue | Impact | Resolution |
|---|---|---|---|---|
| ADR-001 | Database Schema v2.0 §Schema Domains, Domain Area table | The document alternately describes 33 unified tables and lists 37 named entities in the reconciliation inventory. | The implementation may appear incomplete if every list entry is not represented. | Implement every explicitly named entity; record the reconciliation as complete and retain named table inventory. |
| ADR-002 | Architecture v0.1/v2.0 and Pasted Master Directive | Docker, PostgreSQL, FastAPI, LangGraph, React, and PostgreSQL-specific execution are required, but no credentials or running services are supplied. | External provider calls and Docker/production database execution cannot be verified locally. | Use SQLite-compatible local persistence, restricted-process fallback, mock/provider-neutral interfaces, and configurable PostgreSQL adapter. |
| ADR-003 | Pasted directive and SDD | Experimental routing and compensation formulas are open research decisions. | Premature hardcoding would imply scientific validation. | Keep policies/configuration versioned and clearly label them experimental. |
