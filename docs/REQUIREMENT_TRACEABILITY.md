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
