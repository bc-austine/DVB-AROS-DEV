$ErrorActionPreference = "Stop"
$Repo = if ($env:AROS_REPOSITORY) { $env:AROS_REPOSITORY } else { "bc-austine/DVB-AROS-DEV" }
$Root = if ($env:AROS_WORKSPACE) { $env:AROS_WORKSPACE } else { (Get-Location).Path }
Write-Host "DVB-AROS local OpenCode preflight"
foreach ($cmd in @("git", "python", "node", "opencode", "gh")) {
  if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "$cmd is required. Install it using its official free distribution." }
}
$py = & python --version
if ($py -notmatch "Python 3\.(1[1-9]|[2-9][0-9])") { throw "Python 3.11+ is required." }
$nodeMajor = [int]((& node -p "process.versions.node.split('.')[0]"))
if ($nodeMajor -lt 22) { throw "Node.js 22+ is required." }
& gh auth status *> $null
if ($LASTEXITCODE -ne 0) { throw "Authenticate using GitHub CLI with DEV-only permissions." }
if (-not (Test-Path (Join-Path $Root ".git"))) { throw "Workspace is not a DEV repository. Clone it manually, then rerun." }
$remote = (& git -C $Root remote get-url origin)
if ($remote -notmatch [regex]::Escape($Repo)) { throw "Origin is not the authorised DEV repository." }
$status = (& git -C $Root status --porcelain)
if ($status) { throw "Worktree is dirty. Nothing was changed; preserve/review your changes first." }
Write-Host "Prerequisites valid. No fetch, pull or task-context load was performed."
Write-Host "Use the managed launcher only after shared lock and process guard are installed."
