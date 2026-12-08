# Requirement Traceability

| Requirement | Implementation | Test |
|---|---|---|
| REQ-01.1 Verbatim capture | `Task.raw_request` | Lifecycle integration |
| REQ-01.5 R2 approval gate | RequirementVersion approval and snapshot guard | Lifecycle integration |
| Context snapshot/hash | `ContextSnapshot`, `snapshot_directory` | Lifecycle integration |
| Token NULL preservation | `normalize_usage` with None values | Unit normalization tests |
| Mandatory/critical gate | `hard_gate` | Evaluation unit/integration coverage |
| Pool read-only boundary | Simulated claim and settlement models | Idempotency and settlement tests |
| Provider-neutral gateway | OpenAI, Anthropic, Gemini, Ollama, vLLM adapters | Missing-key provider test |
| Sandbox fallback | Docker probe plus restricted process | Not verified on Docker daemon |

## Spec 16 mandatory verification list

| Requirement | Implementation | Test |
|---|---|---|
| Valid / invalid signature, tampering, wrong audience, expired, nonce replay, revocation | `service.verify_export` | `test_pool_service.py` export tests |
| Consent failure | `core_pool.create_export` | `test_pool_e2e.py` |
| Cross-tenant denial | RLS policies | `test_pool_rls.py` |
| Unauthorized role; auditor read-only | `ProviderActor.require` | `test_auditor_is_read_only` and role tests |
| Author cannot approve own policy | `service.approve_policy` | policy tests |
| Claimant cannot review own claim | `assign_reviewer`, `decide`, `pick_reviewer` | `test_claimant_cannot_review_their_own_claim` |
| Missing usage never zero | `rules.calculate` | unit `test_pool_rules.py` |
| Score 0.800 passes, 0.799 manual; failed gate blocks | `rules.score`, `route_claim` | unit tests |
| Reserve exactly 10% auto; above needs two-person review | `route_claim`, `quorum_requirement` | unit and service tests |
| Insufficient reserve blocks; no negative balance; no partial settlement | `service.settle`, CHECK constraint | service tests, `test_reconciliation_detects_ledger_drift...` |
| Duplicate and concurrent settlement | idempotency keys, row locks | service concurrency tests |
| Independent appeal reviewers; conflicts escalate | `vote_appeal`, `evaluate_quorum` | appeal tests |
| Callback signature and state version; duplicate and out-of-order | `core_pool.receive_callback` | `test_pool_e2e.py` |
| Deletion respects active appeals; idempotent retention | `workers.run_retention` | `test_pool_retention.py` |
| Reconciliation detects drift | `service.reconcile` | drift test |
