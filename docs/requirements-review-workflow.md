# Requirements review workflow — implementation guide

## Product flow

```mermaid
flowchart TD
  A[User enters plain text and selects an authorized repository] --> B[Create task]
  B --> C[Backend captures hidden source snapshot]
  C --> C1[Hash exact request and repository tree]
  C --> D[Extract bounded repository text, documents, and image OCR]
  D --> E[Search Tavily with short sanitized task keywords]
  E --> F[Qwen 3 4B drafts review v1.0]
  F --> G[User edits review document]
  G --> H[Qwen reevaluates and saves next immutable version]
  H --> G
  G --> I[User accepts exact review hash]
  I --> J[Persist approved requirement and acceptance criteria]
  J --> K[Qwen generates only needed PRD, SDD, UI, architecture, or test docs]
  K --> L[User accepts generated documents]
  L --> M[Create hash-bound harness handoff]
  M --> N[Harness executes in authorized workspace]
  N --> O[Capture post snapshot and change manifest]
  O --> P[Qwen evaluates accepted criteria]
  P --> Q[Deterministic mandatory/critical gate records outcome]
```

## Data contract and persistence

The source snapshot is internal workflow state. It is not returned to the browser or shown in the interface. `requirement_source_snapshot` stores the exact task request, SHA-256 of its UTF-8 bytes, repository branch/commit/dirty state, repository tree hash, per-file hashes and snapshot lineage. The repository snapshot only stores file hashes and redaction metadata; extracted file text is read for model analysis only when the current file hash still matches the captured source.

`schemas/requirement_snapshot_schema.json` describes the hidden source record. `schemas/requirements_review_schema.json` is used both as Qwen's constrained output format and as the server-side JSON Schema validator. The review document contains the original user request, explicit requirements, sourced recommendations, outcomes, scope, constraints, assumptions, flow, acceptance criteria, and open questions. It deliberately excludes PRD/SDD/design content until requirements acceptance.

Every review has a monotonically increasing task version and `parent_review_id`. Editing creates a new immutable review. Acceptance requires the current document SHA-256 and creates the approved R2 requirement version and its acceptance criteria. The generated document rows have independent hashes and acceptance state. Harness handoff is rejected until the requirement review and every generated document are accepted. Post snapshots are linked to that handoff and preserve the change manifest plus automatic Qwen evaluation.

## API sequence

1. Create and authorize a project repository in Settings.
2. Submit task text; `POST /api/tasks` stores it and creates the private source snapshot.
3. `POST /api/tasks/{task_id}/requirements/reviews?actor_user_id=...` parses the request, verifies captured repository hashes, performs optional Tavily research, and creates review v1.0. The companion GET route returns the review version tree.
4. Edit the review and call `POST /api/requirements/reviews/{review_id}/revisions`. The server reruns Qwen against the exact captured input, repository state, allowed source IDs, and edited review, then saves the next version.
5. Accept the selected revision with its `document_sha256` at `POST /api/requirements/reviews/{review_id}/accept`.
6. Generate necessary project documents at `POST /api/requirements/reviews/{review_id}/documents/generate?actor_user_id=...`; review and accept every generated document through `POST /api/tasks/{task_id}/documents/accept`.
7. `POST /api/tasks/{task_id}/harness/handoff?actor_user_id=...` creates the accepted, hash-bound package and private PRE snapshot. Only then are workspace tools enabled.
8. After a successful test run, `POST /api/tasks/{task_id}/snapshots/post` records the POST snapshot/change manifest and automatically runs Qwen evaluation against accepted criteria. The mandatory/critical criterion gate, not the LLM alone, determines the workflow outcome.

## Local model and web research

Set `INSURANCE_LLM_MODEL=qwen3:4b` and `OLLAMA_BASE_URL=http://127.0.0.1:11434`. Task understanding, review generation and revision, project-document generation, chat responses, claim evaluation, and post-snapshot evaluation all use the local Ollama model. Tavily is optional; set `TAVILY_API_KEY` to enable it. Only up to 18 unique sanitized keywords (160 characters maximum) are sent to Tavily; raw requests, repository files, paths, emails, URLs, UUIDs and credential-like values are excluded from the search phrase.

Repository analysis verifies each source file hash before reading it. It supports UTF-8 source/docs, extracts DOCX text locally, extracts PDF text with `pypdf`, and uses local Tesseract when available for up to eight images. The model receives a bounded context. Unsupported or unreadable assets remain represented by their source path and hash in the hidden snapshot.

## Developer checks and operational limits

- Apply the additive Alembic migration `7b2d4f9a1c63`; it creates the snapshot/review/document/handoff/post-snapshot tables and does not drop existing tables.
- Keep pre-snapshot content out of all UI response models and dashboard cards. The editable requirements document is user-visible; its original request is included as requirement context.
- Do not let Tavily receive full prompts or repository context.
- Do not treat Qwen output as completion authority. Use the persisted acceptance criteria and deterministic gate.
- The coding harness remains governed by the existing tool approval and sandbox controls; handoff does not authorize unrestricted repository or network access.
- This system still requires production identity/access controls, retention policy, monitoring, and an operational Ollama/Tavily setup before public deployment.
