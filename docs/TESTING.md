# Testing

Backend tests use pytest and pytest-cov against isolated PostgreSQL schemas. Docker Compose provides the local PostgreSQL service; set `TEST_DATABASE_URL` to use another PostgreSQL test database.

The test command starts PostgreSQL, runs the backend suite, and builds the frontend:

```powershell
docker compose up -d postgres
.\.venv\Scripts\python.exe -m pytest -q --cov=src/st_app --cov=src/domain --cov-fail-under=80
npm run build
```

Tests create isolated PostgreSQL schemas and drop them at session end. Set `TEST_DATABASE_URL` to use a dedicated PostgreSQL test database; the default points to the local Compose service.

Latest local verification (2026-12-05): 109 backend tests passed and 2 symlink tests skipped. Frontend build and ESLint passed, with 8 Vitest tests passing.
