# Optional launcher: Tor check + bot (same as python bot.py with TELEGRAM_AUTO_START_TOR)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..

$python = Join-Path $PWD "venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "venv not found. Create: python -m venv venv; .\venv\Scripts\pip install -r requirements.txt" -ForegroundColor Yellow
    $python = "python"
}

Write-Host "Starting Haystack bot (Tor auto-start via bot.py if enabled)..."
& $python bot.py
exit $LASTEXITCODE
