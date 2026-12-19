#!/usr/bin/env bash
set -euo pipefail
REPO="${AROS_REPOSITORY:-bc-austine/DVB-AROS-DEV}"
[ "$REPO" = "bc-austine/DVB-AROS-DEV" ] || { echo "This provisioner is restricted to bc-austine/DVB-AROS-DEV."; exit 2; }
ROOT="${AROS_WORKSPACE:-$PWD}"
HOME_AROS="${HOME}/.dvbaros"
VENV="$HOME_AROS/venv"
NPM_PREFIX="$HOME_AROS/npm"
command -v git >/dev/null || { echo "Git is required."; exit 2; }
command -v python3 >/dev/null || { echo "Python 3.11+ is required."; exit 2; }
python3 -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ required"'
command -v node >/dev/null || { echo "Node.js 22+ is required."; exit 2; }
node -e 'if(Number(process.versions.node.split(".")[0])<22)process.exit(1)'
command -v gh >/dev/null || { echo "Install GitHub CLI from https://cli.github.com/"; exit 2; }
gh auth status >/dev/null 2>&1 || { echo "Authenticate GitHub CLI with DEV-only permissions first."; exit 2; }
gh auth setup-git
if [ ! -d "$ROOT/.git" ]; then echo "Clone the DEV repository manually, then rerun."; exit 2; fi
REMOTE="$(git -C "$ROOT" remote get-url origin)"
case "$REMOTE" in
  https://github.com/*) REMOTE_PATH="${REMOTE#https://github.com/}" ;;
  git@github.com:*) REMOTE_PATH="${REMOTE#git@github.com:}" ;;
  ssh://git@github.com/*) REMOTE_PATH="${REMOTE#ssh://git@github.com/}" ;;
  *) echo "Origin must be the official GitHub DEV repository URL."; exit 2 ;;
esac
REMOTE_PATH="${REMOTE_PATH%.git}"
[ "$REMOTE_PATH" = "$REPO" ] || { echo "Origin is not the authorised DEV repository."; exit 2; }
if [ -n "$(git -C "$ROOT" status --porcelain)" ]; then echo "Dirty worktree; no changes made."; exit 2; fi
mkdir -p "$HOME_AROS"
python3 -m venv "$VENV"
"$VENV/bin/python" -m pip install --upgrade pip
"$VENV/bin/python" -m pip install -e "$ROOT[dev]"
if ! command -v opencode >/dev/null || ! opencode --version 2>&1 | grep -q "2.6.4"; then
  npm install --prefix "$NPM_PREFIX" @opencode/cli@2.6.4
fi
echo "Provisioned Python environment at $VENV"
echo "OpenCode CLI target: $NPM_PREFIX/bin/opencode (add this directory to PATH if needed)"
echo "No repository fetch/pull or task-context load was performed."
