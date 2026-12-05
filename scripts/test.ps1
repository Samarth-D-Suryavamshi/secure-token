$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
docker compose up -d postgres
if ($LASTEXITCODE -ne 0) {
    throw "PostgreSQL test service failed to start."
}
& .\.venv\Scripts\python.exe -m pytest -q --cov=src/st_app --cov=src/domain --cov-fail-under=80
if ($LASTEXITCODE -ne 0) {
    throw "Backend tests failed."
}
npm run build
if ($LASTEXITCODE -ne 0) {
    throw "Frontend build failed."
}
