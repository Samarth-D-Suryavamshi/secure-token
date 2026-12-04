# Secure Token (ST) v2.0

Local-first implementation of the Secure Token lifecycle. The backend is a modular FastAPI monolith with SQLAlchemy, SQLite compatibility, provider-neutral model adapters, a restricted/Docker sandbox fallback, a hard evaluation gate, and an explicitly simulated insurance-pool boundary.
A working model of reducing coding agent token consumption.

## Prerequisites

- Windows PowerShell
- Python 3.11+
- Node.js 20+
- Docker Desktop optional

## Start

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
npm install
.\scripts\start.ps1
```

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

## Documentation

Project documentation is maintained under [`docs/`](docs/README.md), including the Phase 0 repository audit, module status, limitations, architecture, database design, API, security, testing, and development log.
