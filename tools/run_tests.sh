#!/bin/bash
# Run the tests (Linux / WSL only).
# Usage: tools/run_tests.sh [pytest args...]
# Uses $ORANGEJUDGE_VENV (default ~/.venvs/orangejudge); creates it and installs tools/requirements-dev.txt
# when the venv or a test dependency is missing.
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${ORANGEJUDGE_VENV:-$HOME/.venvs/orangejudge}"
if [ ! -x "$VENV/bin/python" ]; then
    /usr/bin/python3 -m venv "$VENV"
fi
if ! "$VENV/bin/python" -c "import pytest, fakeredis, flask" 2>/dev/null; then
    "$VENV/bin/pip" install -q -r "$REPO/tools/requirements-dev.txt"
fi
cd "$REPO"
PYTHONDONTWRITEBYTECODE=1 exec "$VENV/bin/python" -m pytest "$@"
