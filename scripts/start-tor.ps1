# Start native Tor (D:\Tor), not Docker
$ErrorActionPreference = "Stop"
$nativeScript = "D:\Tor\start-tor.ps1"
if (Test-Path $nativeScript) {
    & $nativeScript
    exit $LASTEXITCODE
}

$torExe = $env:TOR_EXE_PATH
if (-not $torExe) { $torExe = "D:\Tor\tor\tor.exe" }
$torRc = $env:TOR_CONFIG_PATH
if (-not $torRc) { $torRc = "D:\Tor\data\torrc" }

if (-not (Test-Path $torExe)) {
    Write-Host "ERROR: Tor not found at $torExe" -ForegroundColor Red
    Write-Host "Install Tor Expert Bundle to D:\Tor or set TOR_EXE_PATH in .env"
    exit 1
}

Write-Host "Starting Tor (foreground): $torExe -f $torRc"
& $torExe -f $torRc
