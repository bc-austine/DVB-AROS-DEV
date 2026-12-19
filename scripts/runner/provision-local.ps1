$ErrorActionPreference = "Stop"
$Repo = if ($env:AROS_REPOSITORY) { $env:AROS_REPOSITORY } else { "bc-austine/DVB-AROS-DEV" }
$Root = if ($env:AROS_WORKSPACE) { $env:AROS_WORKSPACE } else { (Get-Location).Path }
$HomeAros = Join-Path $HOME ".dvbaros"
$Venv = Join-Path $HomeAros "venv"
$NpmPrefix = Join-Path $HomeAros "npm"
foreach ($cmd in @("git", "python", "node", "gh", "npm")) {
  if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "$cmd is required; install its official free distribution." }
}
$py = & python --version
if ($py -notmatch "Python 3\.(1[1-9]|[2-9][0-9])") { throw "Python 3.11+ is required." }
$nodeMajor = [int]((& node -p "process.versions.node.split('.')[0]"))
if ($nodeMajor -lt 22) { throw "Node.js 22+ is required." }
& gh auth status *> $null
if ($LASTEXITCODE -ne 0) { throw "Authenticate GitHub CLI with DEV-only permissions first." }
& gh auth setup-git
if (-not (Test-Path (Join-Path $Root ".git"))) { throw "Clone the DEV repository manually, then rerun." }
$remote = (& git -C $Root remote get-url origin)
$remotePath = $remote -replace '^(https://github\.com/|git@github\.com:|ssh://git@github\.com/)', ''
$remotePath = $remotePath -replace '\.gitif ((& git -C $Root status --porcelain)) { throw "Dirty worktree; no changes made." }
New-Item -ItemType Directory -Force -Path $HomeAros | Out-Null
if (-not (Test-Path $Venv)) { & python -m venv $Venv }
$VenvPython = Join-Path $Venv "Scripts\python.exe"
& $VenvPython -m pip install -e $Root
if (-not (Get-Command opencode -ErrorAction SilentlyContinue) -or ((& opencode --version 2>&1) -notmatch "2.6.4")) {
  & npm install --prefix $NpmPrefix "@opencode/cli@2.6.4"
}
Write-Host "Provisioned Python environment at $Venv"
Write-Host "Add $NpmPrefix to PATH if OpenCode is not already on PATH."
Write-Host "No repository fetch/pull or task-context load was performed."
, ''
if ($remotePath -ne $Repo) { throw "Origin is not the authorised DEV repository." }
if ((& git -C $Root status --porcelain)) { throw "Dirty worktree; no changes made." }
New-Item -ItemType Directory -Force -Path $HomeAros | Out-Null
if (-not (Test-Path $Venv)) { & python -m venv $Venv }
$VenvPython = Join-Path $Venv "Scripts\python.exe"
& $VenvPython -m pip install -e $Root
if (-not (Get-Command opencode -ErrorAction SilentlyContinue) -or ((& opencode --version 2>&1) -notmatch "2.6.4")) {
  & npm install --prefix $NpmPrefix "@opencode/cli@2.6.4"
}
Write-Host "Provisioned Python environment at $Venv"
Write-Host "Add $NpmPrefix to PATH if OpenCode is not already on PATH."
Write-Host "No repository fetch/pull or task-context load was performed."
