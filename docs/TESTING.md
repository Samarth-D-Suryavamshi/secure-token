# Testing

Backend tests use pytest and pytest-cov. Integration tests use FastAPI TestClient and SQLite.

The test command is:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --cov=src/st_app --cov=src/domain --cov-fail-under=80
npm run build
```

Latest automated result:

- 65 backend tests passed, 2 symlink tests skipped (Windows privilege limitation)
- 81.05% measured coverage
- Frontend production build passed
- Frontend lint passed with 0 errors and 0 warnings
- Ruff passed
- `pip check` passed
- Alembic upgrade/downgrade/re-upgrade integration test passed
