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

## API

- OpenAPI documentation: `http://127.0.0.1:8000/docs`
- Health: `GET /api/health`
- Projects, tasks, requirements, snapshots, routing, evaluation, claims

## Verification

```powershell
.\scripts\test.ps1
```

Provider credentials are environment-only. Never place credentials in `.env`, source control, or provider request payloads.

## Database migration

The current Alembic head is `aa12c34d5678`. It allows post-change snapshots to exist when no requirements-review handoff is present, while preserving the handoff foreign key for workflows that use it.

PostgreSQL connection defaults and pooling are controlled by `DATABASE_URL`, `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`, `DATABASE_POOL_TIMEOUT`, `DATABASE_CONNECT_TIMEOUT`, and `DATABASE_STATEMENT_TIMEOUT_MS`.

## Documentation

Project documentation is maintained under [`docs/`](docs/README.md), including the Phase 0 repository audit, module status, limitations, architecture, database design, API, security, testing, and development log.
