#!/usr/bin/env bash
set -euo pipefail
ROOT="${AROS_WORKSPACE:-$PWD}"
HOME_AROS="${HOME}/.dvbaros"
export PATH="$HOME_AROS/venv/bin:$HOME_AROS/npm/bin:$PATH"
PYTHON="$HOME_AROS/venv/bin/python"
if [ ! -x "$PYTHON" ]; then echo "Run scripts/runner/provision-local.sh first."; exit 2; fi
exec "$PYTHON" "$ROOT/scripts/runner/run_local.py" "$@"
