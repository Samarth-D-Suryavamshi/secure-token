# Testing

## Layers

| Layer | Tool | Location | What it covers |
|---|---|---|---|
| Unit | pytest | `tests/unit/` | Pure logic: usage normalisation, routing, provider chain, tools, Git commits, Pool rules engine |
| Integration | pytest + real PostgreSQL | `tests/integration/` | API and services end to end: identity and RBAC, requirements, snapshots, review, artifacts, harness and agents (stubbed gateway), quality, context, Pool (RLS, signatures, settlement, retention), claim preview |
| Frontend unit | Vitest + Testing Library | `src/frontend/**/*.test.tsx` | Pages, RBAC map, workflow panel |
| Browser journeys | Playwright | `e2e/` | Real browser against a real API and worker in a throwaway schema: role consoles and use-case journeys |
| Load | pytest + real uvicorn + PostgreSQL | `tests/load/` | 50 users at once (sign-in, projects, tasks, lists), 20 members writing one project, 100 parallel failed logins: no 5xx, no lost writes, no cross-user leaks, p95 < 10 s |
| Concurrency | pytest + threads | `tests/integration/test_worker_concurrency.py`, `test_notifications.py` | 10 workers racing for tasks (unique claims, cap of 3 per project), 6 parallel outbox dispatchers (each event once) |
| Security sweep | pytest | `tests/integration/test_idor_sweep.py` | Every route with an id in its path (100+), called as an outsider and anonymously against a real project: nothing succeeds, leaks or 500s |
| Failure injection | pytest | `tests/integration/test_failure_injection.py` | Database outage and pool exhaustion (503), malformed and hostile bodies, NUL bytes, garbage ids: never a 500 |
| Live capability | `scripts/capability_run.py` | — | One real task through a real model (optional) |
| Token benchmark | `scripts/benchmark.py` | — | Baseline single agent vs ST on the same cases and model; results in `TOKEN_BENCHMARK.md` |

Integration tests create isolated PostgreSQL schemas and drop them afterwards; set `TEST_DATABASE_URL` to use a
dedicated database. Model calls are stubbed, so no API keys are needed. Git auto-commit is off under pytest unless
a test turns it on.

## Running

```powershell
docker compose up -d postgres
.\.venv\Scripts\python.exe -m pytest tests/unit -q
.\.venv\Scripts\python.exe -m pytest tests/integration -q
npx vitest run
pwsh scripts/check.ps1                 # everything: ruff, mypy, pytest, tsc, eslint, vitest, build
$env:ST_RUN_E2E="1"; pwsh scripts/check.ps1   # plus Playwright
```

## Latest results

See the bottom of [STATUS.md](STATUS.md) for the most recent full run.

### 2026-12-10 (final, `scripts/check.ps1`, after merging every branch)

| Check | Result |
|---|---|
| Ruff, mypy (93 source files) | clean |
| Pytest (unit, integration, 50-user load) | **610 passed**, 3 skipped (symlink tests: Windows forbids symlinks without privileges), 2 deselected (live-provider tests, opt-in) |
| Vitest | 85 passed |
| TypeScript, ESLint, production build | clean |
| Playwright E2E | not run in this gate (`ST_RUN_E2E=1`) |
| Live providers (`check_providers.py --ping`) | Gemini 429/503, Mistral 402; no working cloud model with current keys |

Test strategy decisions (real PostgreSQL, stub adapters not the gateway, a regression test per bug, load tests on a
real server, live checks by script) are in [DECISIONS.md](DECISIONS.md#test-strategy-decisions).

### 2026-12-09

| Check | Result |
|---|---|
| Ruff, mypy (72 source files) | clean |
| Unit tests | 88 passed, 3 skipped (symlink tests: Windows forbids symlink creation without privileges) |
| Integration tests | 276 passed |
| Vitest | 46 passed |
| TypeScript, ESLint, production build | clean |

## Not covered by automated tests

- Live cloud providers (only the stubbed gateway and a manual capability run).
- Docker sandbox isolation on the deployment host.
- Real SMTP delivery (the file outbox is tested).
- Real network delivery between a remote provider and Core (an in-process signed transport is tested).
