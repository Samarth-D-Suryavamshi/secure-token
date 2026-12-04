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
