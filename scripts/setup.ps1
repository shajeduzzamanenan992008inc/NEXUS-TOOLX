# NEXUS TOOLX — Windows PowerShell Setup Script
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Write-Host "==> Creating Python 3.12 virtual environment..."
if (Get-Command uv -ErrorAction SilentlyContinue) {
    uv venv --python 3.12 .venv
    uv pip install --python .venv/Scripts/python.exe -r requirements-dev.txt
} else {
    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
}

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "==> Created .env from .env.example — update JWT_SECRET before production use."
}

Write-Host "==> Initializing database and seeding verified native tools..."
.\.venv\Scripts\python.exe main.py init-db

Write-Host "==> Installing dashboard dependencies and building React + TypeScript UI..."
Push-Location dashboard
npm install
npm run build
Pop-Location

Write-Host "==> Setup complete. Start API with: .\.venv\Scripts\python.exe main.py api"
