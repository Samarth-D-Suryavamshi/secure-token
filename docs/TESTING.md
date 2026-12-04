# Testing

Backend tests use pytest and pytest-cov. Integration tests use FastAPI TestClient and SQLite.

The test command is:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --cov=src/st_app --cov=src/domain --cov-fail-under=80
npm run build
```

Latest automated result:

- 28 backend tests passed
- 81.89% measured coverage
- Frontend production build passed
