# Secure Token (ST) v2.0

Implementation of the Secure Token lifecycle. The backend is a modular FastAPI monolith using PostgreSQL through SQLAlchemy, provider-neutral model adapters, a restricted/Docker sandbox fallback, a hard evaluation gate, and an explicitly simulated insurance-pool boundary.
A working model of reducing coding agent token consumption.

## Prerequisites

- Windows PowerShell
- Python 3.11+
- Node.js 20+
- Docker Desktop

## Start

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose up -d postgres
$env:DATABASE_URL = "postgresql+psycopg://secure_token:secure_token_dev_only@127.0.0.1:5432/secure_token"
.\.venv\Scripts\python.exe -m alembic upgrade head
npm install
.\scripts\start.ps1
```

PostgreSQL is the only supported database. For containerized operation, `docker compose up --build` uses the internal PostgreSQL URL (`postgres` hostname) and the persistent PostgreSQL volume. The existing project data has already been migrated to PostgreSQL.

In a second terminal:

```powershell
npm run dev
```

Open `http://127.0.0.1:5173`.

Commands run through the tools need Docker. To run them without isolation, set `$env:ST_ALLOW_UNSANDBOXED="true"` before starting the API; they can then reach any file your user can.

## Accounts and sign-in

Accounts are invitation-only (spec 02). Create the first account, then sign in at `http://127.0.0.1:5173`:

```powershell
.\.venv\Scripts\python.exe -m src.st_app.bootstrap create-user --email you@example.test --name "You"
```

Further users join through invitations issued in **Settings → Team**.

## Simulated Insurance Pool (spec 16)

The Pool is an **internal simulation**: synthetic data and simulated credits only. It involves no real money, insurance, payments or legal process, and it never changes Core task outcomes.

```powershell
.\.venv\Scripts\python.exe -m src.st_app.bootstrap seed-pool-demo     # Provider A/B tenants; prints credentials once
.\.venv\Scripts\python.exe -m src.st_app.pool.workers outbox --loop  # signed callbacks to Core
.\.venv\Scripts\python.exe -m src.st_app.pool.workers settle --loop  # settles approved claims
.\.venv\Scripts\python.exe -m src.st_app.pool.workers retention       # evidence retention
```

The provider portal is at `http://127.0.0.1:5173/provider`. The operating flow is in [`docs/POOL_OPERATIONS.md`](docs/POOL_OPERATIONS.md).

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | local dev URL | PostgreSQL connection (only supported DB) |
| `DATABASE_POOL_SIZE` / `_MAX_OVERFLOW` / `_POOL_TIMEOUT` / `_CONNECT_TIMEOUT` / `_STATEMENT_TIMEOUT_MS` | driver defaults | Connection pooling |
| `ST_COOKIE_SECURE` | `false` in dev | Set `true` behind HTTPS |
| `ST_SESSION_IDLE_MINUTES` / `ST_SESSION_ABSOLUTE_HOURS` | spec 02 values | Session lifetime |
| `ST_REQUIRE_MFA_FOR_PRIVILEGED` | spec default | Enforce TOTP for privileged actions |
| `ST_BOOTSTRAP_PASSWORD` | prompt | Non-interactive password for `bootstrap create-user` |
| `ST_KEY_DIR` | `.st_keys` | Ed25519 signing key storage |
| `ST_DATA_ENCRYPTION_KEY` | generated in key dir | Encrypts stored provider service tokens |
| `ST_CORE_ISSUER` | `st-core-local` | Issuer in signed evidence exports |
| `ST_POOL_DB_ROLE` | `st_pool_rls` | Restricted RLS role used for all Pool transactions |
| `ST_POOL_RATE_CLAIMS` / `_APPEALS` / `_DECISIONS` / `_EXPORTS` | 10 / 5 / 30 / 30 per minute | Pool rate limits |
| `ST_REPOSITORY_ROOT`, `ST_ALLOW_UNSANDBOXED` | — | Workspace and sandbox controls |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY`, `*_BASE_URL`, `QWEN_MODEL` | — | Model providers (environment only) |
| `ST_AGENT_MODEL` / `ST_AGENT_TIMEOUT_SECONDS` | unset / 300 | Pin agent calls to one registered model (e.g. `qwen3:4b`); grants and budgets still apply |
| `ST_REAUTH_WINDOW_SECONDS` | 300 | Step-up validity in seconds; can only be shortened |

`INSURANCE_*` variables belong to the retired legacy claim engine. Its HTTP mutations now return `410 Gone`.

## API

- OpenAPI documentation: `http://127.0.0.1:8000/docs`
- Health: `GET /api/health`
- Projects, tasks, requirements, snapshots, routing, evaluation
- Identity: `/api/v1/auth/*`, `/api/v1/me`, `/api/v1/projects/*`
- Core Pool bridge: `/api/v1/projects/{id}/pool-*`, `/core/v1/pool-callbacks/claim-status`
- Provider API: `/api/provider/v1/*` (separate audience, own session)

## Verification

```powershell
.\scripts\check.ps1                            # ruff, mypy, pytest (deprecations as errors), tsc, eslint, vitest, build
$env:ST_RUN_E2E = "1"; .\scripts\check.ps1     # also the Playwright browser journeys (needs PostgreSQL)
npx playwright test                            # browser journeys alone; e2e/serve.py seeds an isolated schema
```

User journeys UC1–UC6 (onboarding, role denials, debug a repository, build a product, failure and retry,
concurrent review) are in `tests/integration/test_journeys.py`. Live capability runs against a local model:

```powershell
.\.venv\Scripts\python.exe scripts\capability_run.py --scenario all --model qwen3:4b   # appends docs/CAPABILITY_RESULTS.md
.\.venv\Scripts\python.exe -m pytest -m live                                          # the same as tests; skips without Ollama
```

Provider credentials are environment-only. Never place credentials in `.env`, source control, or provider request payloads.

## Database migration

The current Alembic head is `c7a1e5d2f903` (spec 16 provider domain with forced RLS). It creates the `st_pool_rls` role, so `alembic upgrade head` must run as a role allowed to `CREATE ROLE`.

PostgreSQL connection defaults and pooling are controlled by `DATABASE_URL`, `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`, `DATABASE_POOL_TIMEOUT`, `DATABASE_CONNECT_TIMEOUT`, and `DATABASE_STATEMENT_TIMEOUT_MS`.

## Documentation

Project documentation is maintained under [`docs/`](docs/README.md), including the Phase 0 repository audit, module status, limitations, architecture, database design, API, security, testing, and development log.
