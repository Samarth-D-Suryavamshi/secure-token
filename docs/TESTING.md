# Testing

Backend tests use pytest and pytest-cov. Integration tests use FastAPI TestClient and SQLite.

The test command is:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --cov=src/st_app --cov=src/domain --cov-fail-under=80
npm run build
```

Latest automated result:

- 56 backend tests passed, 1 symlink test skipped
- 82.20% measured coverage
- Frontend production build passed
- Frontend lint passed with 9 Fast Refresh warnings and no errors
- Ruff passed
- `pip check` passed
- Alembic upgrade/downgrade/re-upgrade integration test passed
