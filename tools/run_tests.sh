#!/bin/bash
# Run the unit tests (Linux / WSL only).
# Usage: tools/run_tests.sh [pytest args...]
# Uses $ORANGEJUDGE_VENV (default ~/.venvs/orangejudge) and creates it on first run.
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${ORANGEJUDGE_VENV:-$HOME/.venvs/orangejudge}"
if [ ! -x "$VENV/bin/python" ]; then
    /usr/bin/python3 -m venv "$VENV"
    "$VENV/bin/pip" install -q -r "$REPO/tools/requirements.txt" pytest
fi
cd "$REPO"
PYTHONDONTWRITEBYTECODE=1 exec "$VENV/bin/python" -m pytest "$@"
