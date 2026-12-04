#!/bin/bash
# Run the end-to-end tests against a real judge_server (needs docker; Linux / WSL).
# Usage: tools/run_e2e.sh [pytest args...]   (default: the whole suite, as root in the backend image;
#        tools/run_e2e.sh tests/e2e runs only the end-to-end tests)
# Starts the orangejudge-e2e compose project and always removes it (and its sandbox volume) afterwards.
set -u
cd "$(dirname "$0")/.."
compose=(docker compose -f docker-compose-e2e.yml)
"${compose[@]}" build tests || exit $?
"${compose[@]}" run --rm tests "$@"
rc=$?
"${compose[@]}" down -v --remove-orphans
exit $rc
