# API Reference

## Core

- `GET /api/health`
- `POST /api/users?display_name=...`
- `POST /api/projects`
- `GET /api/projects`
- `POST /api/tasks`
- `GET /api/tasks`
- `POST /api/tasks/{task_id}/requirements`
- `POST /api/requirements/{version_id}/approve`
- `POST /api/tasks/{task_id}/snapshot`
- `POST /api/routing/decide`
- `POST /api/evaluations`

## Simulated Pool

- `POST /api/claims`
- `POST /api/claims/{claim_id}/simulate-settlement?amount=...`

Duplicate claim requests return the existing claim for the same idempotency key. Settlement is simulated, transactional, and idempotent.

## Phase 1 — Requirements

- `POST /api/requirements/{version_id}/findings`
- `GET /api/requirements/{version_id}/findings`
- `POST /api/requirements/{version_id}/questions`
- `GET /api/requirements/{version_id}/questions`
- `POST /api/requirements/questions/{question_id}/answers`
- `GET /api/requirements/questions/{question_id}/answers`
- `POST /api/requirements/{version_id}/reject`
- `POST /api/requirements/{version_id}/successor`
- `GET /api/tasks/{task_id}/requirement-versions`

Approved versions are immutable. Successors preserve `supersedes_version_id` and remain `PENDING` until separately approved.

## Phase 1 — Context

- `POST /api/tasks/{task_id}/snapshots/post`
- `GET /api/tasks/{task_id}/snapshots`
- `POST /api/context-items/{item_id}/classification`
- `POST /api/projects/{project_id}/memory`
- `POST /api/projects/{project_id}/memory/{memory_id}/conflict`
- `GET /api/tasks/{task_id}/context-reconstruction`

Context classifications are `CURRENT`, `STALE`, `MISSING`, `CONFLICTING`, `UNAVAILABLE`, or `EXCLUDED` and require evidence-backed reasons. Post snapshots include added, modified, deleted, and unchanged entries.

## Phase 2 — Controlled Coding Agent

- `GET /api/tools/registry`
- `POST /api/tools/execute`
- `GET /api/tasks/{task_id}/tool-operations?user_id={user_id}`

The registry exposes `read_file`, `list_directory`, `search_code`, `create_file`, `modify_file`, `apply_patch`, `inspect_diff`, `run_command`, and `run_tests`.

Tool execution requires matching task/project ownership and an authorized project workspace. Tool arguments use Pydantic validation, paths are workspace-resolved, shell metacharacters are rejected, and mutations preserve before/after hashes and operation audits.
