
$ErrorActionPreference = "Stop"

# Resolve project root independently of the caller's working directory.
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

# Configure the canonical project database.
$dbPath = Join-Path $projectRoot "secure_token.db"

if (-not (Test-Path $dbPath -PathType Leaf)) {
    throw "ST database does not exist: $dbPath"
}

$dbPath = (Resolve-Path $dbPath).Path
$normalizedDbPath = $dbPath.Replace('\', '/')

$env:DATABASE_URL = "sqlite:///$normalizedDbPath"

Write-Host "ST project root: $projectRoot"
Write-Host "ST database: $dbPath"

# Apply migrations using the same DATABASE_URL as the application.
& .\.venv\Scripts\python.exe -m alembic upgrade head

if ($LASTEXITCODE -ne 0) {
    throw "Alembic migration failed."
}

# Verify the actual SQLite database file and migration revision.
@'
import os
from pathlib import Path
from sqlalchemy import inspect, text
from src.st_app.database import engine

expected = Path(os.environ["DATABASE_URL"].replace("sqlite:///", "", 1)).resolve()

with engine.connect() as conn:
    actual = Path(
        conn.exec_driver_sql("PRAGMA database_list").fetchone()[2]
    ).resolve()

    revision = conn.execute(
        text("SELECT version_num FROM alembic_version")
    ).scalar()

tables = set(inspect(engine).get_table_names())

print("Application engine:", engine.url)
print("Expected database:", expected)
print("Actual database:", actual)
print("Migration revision:", revision)
print("Audit table:", "tool_operation_audit" in tables)

assert actual == expected, "Application connected to an unexpected database."
assert revision is not None, "Alembic revision is missing."
assert "tool_operation_audit" in tables, "Audit table is missing."
'@ | .\.venv\Scripts\python.exe -

if ($LASTEXITCODE -ne 0) {
    throw "Database verification failed."
}

# Start backend.
& .\.venv\Scripts\python.exe -m uvicorn src.st_app.main:app --host 127.0.0.1 --port 8000

if ($LASTEXITCODE -ne 0) {
    throw "Backend startup failed."
}
