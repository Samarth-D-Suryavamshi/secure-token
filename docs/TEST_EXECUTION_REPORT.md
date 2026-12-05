# Test Execution Report

## Latest verification — 2026-12-05

- Backend: 109 tests passed, 2 symlink tests skipped
- Frontend production build: passed
- ESLint: passed
- Vitest: 8 tests passed
- Targeted Ruff checks: passed
- PostgreSQL migration: applied and current (`aa12c34d5678`)
- Live PostgreSQL integration: targeted lifecycle, manifest, review, and settlement tests passed
- Targeted lock/retry fix tests: passed

## Executed

- Earlier backend baseline: 66 tests passed, 2 symlink tests skipped
- Earlier measured coverage: 81.05%
- Historical Ruff baseline: passed
- Historical frontend production build, ESLint, and npm audit checks: passed
- Historical Alembic baseline: `b6d4a8c2e901`

## Not Verified

- Live OpenAI, Anthropic, Gemini, Ollama, or vLLM credentials
- Docker daemon isolation on the target workstation
- Full mypy-clean status across the repository
- Docker restart and rollback recovery smoke tests
- Human adjudication and controlled research experiments
