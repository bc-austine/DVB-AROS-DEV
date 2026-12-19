$ErrorActionPreference = "Stop"
$Root = if ($env:AROS_WORKSPACE) { $env:AROS_WORKSPACE } else { (Get-Location).Path }
$HomeAros = Join-Path $HOME ".dvbaros"
$env:PATH = (Join-Path $HomeAros "venv\Scripts") + ";" + (Join-Path $HomeAros "npm") + ";" + $env:PATH
$Python = Join-Path $HomeAros "venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Run scripts/runner/provision-local.ps1 first." }
& $Python (Join-Path $Root "scripts/runner/run_local.py") @args
exit $LASTEXITCODE
