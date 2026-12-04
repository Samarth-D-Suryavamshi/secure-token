# Insurance Pool integration in ST

The insurance routes and persistence now live in the ST backend. The claim drawer keeps its existing layout and adds a claim reason, claimant statement, and response text. It also displays the evaluation result, evaluator usage, pool totals, investigation counts, and appeals.

## Evaluation and evidence

- Claimant and task ownership plus the Core evidence hash are checked against ST records.
- The Insurance Pool request fields `claimant_id`, `requirement`, `response_text`, `reason`, `input_tokens`, `output_tokens`, `input_rate_per_million`, `output_rate_per_million`, and `evidence` are accepted for compatibility. ST additionally requires `user_id`, an idempotency key, and the Core evidence hash; a supplied `claimant_id` must match `user_id`. Core requirements and verified usage replace claimant-provided values for evaluation and calculation. Submitted token counts and rates are retained only as untrusted audit hints.
- Qwen output is validated against [`evaluation_schema.json`](../schemas/evaluation_schema.json). The policy rules and taxonomy are read from this same `schemas` directory.
- Qwen is advisory. The backend applies the confidence, evidence, usage, historical pricing, policy, coverage, and pool-reserve gates. The model cannot post wallet credits or settle a claim.
- The current ST Core does not store the output artifact contents for the evaluator to compare. Claims therefore remain in manual review even when Qwen recommends approval. Verified usage and prices may still produce a provisional calculation for reviewer consideration.

## Local configuration

Set these in the main app environment based on [`.env.example`](../.env.example):

- `OLLAMA_BASE_URL` and `INSURANCE_LLM_MODEL=qwen3:4b` for the local evaluator.
- `INSURANCE_ADMIN_TOKEN` for pricing and review administration. Keep the actual token in the local `.env`, not in source control.
- `INSURANCE_CLAIM_WINDOW_HOURS` and `INSURANCE_APPEAL_WINDOW_HOURS` configure the simulated policy windows; both default to 72 hours.

Add a verified simulated price through `POST /api/insurance/pricing` with the `X-Insurance-Admin-Token` header and a body containing `schedule_name`, `provider_id`, `model_id`, and `rate_per_million`. New schedules close the previous schedule for that provider/model, and calculations use the rate effective at each recorded model call.

## Main routes

- `POST /api/claims` and `GET /api/claims/{claim_id}` create and inspect claims.
- `POST /api/claims/{claim_id}/evaluate` runs Qwen and persists its schema-validated assessment.
- `GET /api/insurance/dashboard`, `/pool`, `/pricing`, `/investigations`, `/wallet/{user_id}`, and `/settlements/ledger` expose dashboard and accounting data.
- `POST /api/claims/{claim_id}/simulate-settlement` posts only a server-calculated amount after the review gate; the request accepts no payout amount.
- Claim appeals are submitted with `POST /api/claims/{claim_id}/appeals` and decided through the admin-protected `/api/insurance/appeals/{appeal_id}/decision` route.
