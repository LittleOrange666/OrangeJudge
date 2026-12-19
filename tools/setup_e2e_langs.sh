#!/bin/bash
# Install the newest version of every OrangeJudgeLangs language into a langs folder for the end-to-end tests
# (Linux / WSL, needs docker and the OrangeJudgeLangs repository next to this one).
# Usage: tools/setup_e2e_langs.sh [lang...]   (default: all; e.g. tools/setup_e2e_langs.sh go rust)
# Then: E2E_LANGS_DIR=~/.cache/orangejudge-e2e/langs tools/run_e2e.sh tests/e2e/test_languages.py
# The folder is outside the repository on purpose (several GB). Python and Rust are built in a container running as
# root, so remove the folder with: docker run --rm -v ~/.cache/orangejudge-e2e:/w alpine rm -rf /w/langs
set -u
REPO=$(cd "$(dirname "$0")/.." && pwd)
LANGS_REPO=${ORANGEJUDGE_LANGS_REPO:-$REPO/../OrangeJudgeLangs}
WORK=${E2E_LANGS_HOME:-$HOME/.cache/orangejudge-e2e}
VENV=${E2E_LANGS_VENV:-$HOME/.venvs/orangejudge-langs}
export PYTHONDONTWRITEBYTECODE=1
[ -f "$LANGS_REPO/tools.py" ] || { echo "OrangeJudgeLangs not found at $LANGS_REPO"; exit 1; }
mkdir -p "$WORK/langs"
cd "$WORK" || exit 1
cp -r --update=none "$REPO"/langs/* langs/  # C, C++ and plain text from this repository
if [ ! -x "$VENV/bin/python" ]; then
    /usr/bin/python3 -m venv "$VENV" && "$VENV/bin/pip" install -q requests beautifulsoup4 tqdm || exit 1
fi
PY="$VENV/bin/python"

latest_python() {
    "$PY" - "$LANGS_REPO" <<'EOF'
import sys, requests
sys.path.insert(0, sys.argv[1])
from python import find_versions
for v in sorted(find_versions(), key=lambda v: tuple(map(int, v.split("."))), reverse=True):
    if requests.head(f"https://www.python.org/ftp/python/{v}/Python-{v}.tgz").ok:
        print(v)
        break
EOF
}

latest_java() {  # newest Java release listed by Adoptium, empty when it is 25 (installed anyway)
    "$PY" - "$LANGS_REPO" <<'EOF'
import sys
sys.path.insert(0, sys.argv[1])
from java import find_versions
newest = max(map(int, find_versions()[0]))
print(newest if newest != 25 else "")
EOF
}

failed=()
run() {  # run <lang> <answers to the script's prompts>
    echo "=== $1 ($(date +%T)) ==="
    printf "$2" | "$PY" "$LANGS_REPO/$1.py" 2>&1 | tr '\r' '\n' | grep --line-buffered -vE 'Extracting|Downloading: +[0-9]+%|^\s*$'
    local rc=${PIPESTATUS[1]}
    echo "=== $1 exit $rc ($(date +%T)) ==="
    [ "$rc" -eq 0 ] || failed+=("$1")
}

targets=("$@")
[ ${#targets[@]} -eq 0 ] && targets=(pypy go javascript typescript java rust python)
for lang in "${targets[@]}"; do
    case $lang in
        pypy|go|rust|javascript) run "$lang" '1\n' ;;  # 1 = newest
        typescript) run typescript '\n1\n' ;;  # default Node.js, newest TypeScript
        java) j=$(latest_java); run java "25\n${j:+$j\n}0\n" ;;  # 25 LTS and the newest release
        python) run python "$(latest_python)\n" ;;
        *) echo "unknown language $lang"; failed+=("$lang") ;;
    esac
done
du -sh langs
[ ${#failed[@]} -eq 0 ] || { echo "failed: ${failed[*]}"; exit 1; }
