$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
& .\.venv\Scripts\python.exe -m pytest -q --cov=src/st_app --cov=src/domain --cov-fail-under=80
npm run build
