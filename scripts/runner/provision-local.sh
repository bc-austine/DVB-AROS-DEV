#!/usr/bin/env bash
set -euo pipefail
REPO="${AROS_REPOSITORY:-bc-austine/DVB-AROS-DEV}"
BASE_BRANCH="${AROS_BASE_BRANCH:-main}"
ROOT="${AROS_WORKSPACE:-$PWD}"
echo "DVB-AROS local OpenCode preflight"
case "$(uname -s)" in Linux|Darwin) ;; *) echo "Use provision-local.ps1 on Windows."; exit 2;; esac
command -v git >/dev/null || { echo "Git is required."; exit 2; }
command -v python3 >/dev/null || { echo "Python 3.11+ is required."; exit 2; }
python3 -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ required"'
command -v node >/dev/null || { echo "Node.js 22+ is required."; exit 2; }
node -e 'if(Number(process.versions.node.split(".")[0])<22)process.exit(1)' || { echo "Node.js 22+ required."; exit 2; }
command -v opencode >/dev/null || { echo "Install the pinned OpenCode CLI using the official instructions: https://opencode.ai/docs/"; exit 2; }
command -v gh >/dev/null || { echo "GitHub CLI is required for the shared DEV lock."; exit 2; }
gh auth status >/dev/null 2>&1 || { echo "Authenticate with GitHub CLI using a DEV-only account/token before continuing."; exit 2; }
if [ ! -d "$ROOT/.git" ]; then
  echo "Workspace is not a DEV repository. Clone it manually first, then rerun this preflight."
  exit 2
fi
REMOTE="$(git -C "$ROOT" remote get-url origin)"
case "$REMOTE" in *"$REPO"*) ;; *) echo "Origin is not the authorised DEV repository."; exit 2;; esac
if [ -n "$(git -C "$ROOT" status --porcelain)" ]; then
  echo "Worktree is dirty. Preserve/review your changes before any sync; nothing was changed."
  exit 2
fi
echo "Prerequisites valid. This preflight does not fetch, pull or load task context."
echo "Run the managed launcher only after the distributed lock and process guard are installed."
