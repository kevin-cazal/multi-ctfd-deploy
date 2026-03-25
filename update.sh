#!/usr/bin/env bash
#
# update.sh — Pull CTFd to the configured revision, regenerate configs, and start all instances.
#
# Reads config.yaml for:
#   ctfd.revision  — git ref (tag, branch, or commit) to check out
#   instances      — CTFd instances to generate and start
#
# Usage:
#   ./update.sh                # full update: submodule + generate + start
#   ./update.sh --no-start     # update submodule + generate, but don't start containers
#   ./update.sh --setup        # also run automated CTFd setup after starting
#   ./update.sh --setup --wait 120  # setup with custom readiness timeout
#

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

CONFIG="config.yaml"
NO_START=false
RUN_SETUP=false
SETUP_WAIT=60

while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-start) NO_START=true; shift ;;
        --setup)    RUN_SETUP=true; shift ;;
        --wait)     SETUP_WAIT="$2"; shift 2 ;;
        *) echo "Unknown option: $1" >&2; exit 1 ;;
    esac
done

if [[ ! -f "$CONFIG" ]]; then
    echo "Error: ${CONFIG} not found." >&2
    exit 1
fi

# --- Parse ctfd.revision from config.yaml ---
REVISION="$(python3 -c "
import yaml, sys
data = yaml.safe_load(open('${CONFIG}'))
rev = data.get('ctfd', {}).get('revision')
if not rev:
    print('Error: ${CONFIG} must contain ctfd.revision', file=sys.stderr)
    sys.exit(1)
print(rev)
")"

echo "==> CTFd revision: ${REVISION}"

# --- Init / update submodule ---
if [[ ! -d "CTFd/.git" ]] && [[ ! -f "CTFd/.git" ]]; then
    echo "==> Initialising CTFd submodule ..."
    git submodule update --init CTFd
else
    echo "==> Fetching latest CTFd commits ..."
    git -C CTFd fetch --tags --force
fi

# --- Checkout the configured revision ---
echo "==> Checking out CTFd @ ${REVISION} ..."
git -C CTFd checkout "${REVISION}"
echo "    $(git -C CTFd log -1 --oneline)"

# --- Generate docker-compose.yaml + nginx config ---
echo ""
python3 generate_compose.py

# --- Start containers ---
if [[ "$NO_START" == true ]]; then
    echo ""
    echo "==> Skipping container start (--no-start)."
    echo "    Run manually:  docker compose --profile '*' up -d"
else
    echo ""
    echo "==> Starting all instances ..."
    docker compose --profile '*' up -d --build
fi

# --- Automated setup ---
if [[ "$RUN_SETUP" == true ]] && [[ "$NO_START" != true ]]; then
    echo ""
    python3 setup.py --wait "$SETUP_WAIT"
fi
