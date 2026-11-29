# One-shot local setup for Kestrel (Windows PowerShell). CPU only, no credentials needed.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\pip.exe install torch --index-url https://download.pytorch.org/whl/cpu
& .\.venv\Scripts\pip.exe install -r requirements.txt
if (-not (Test-Path "frontend\dist\index.html")) {
    Push-Location frontend; npm install; npm run build; Pop-Location
}
Write-Host "Setup complete. Start with:  .\.venv\Scripts\python.exe -m backend.app   then open http://127.0.0.1:8000"
