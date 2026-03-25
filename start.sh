#!/usr/bin/env bash
#
# start.sh — Start CTFd instances.
#
# Usage:
#   ./start.sh              # start all instances
#   ./start.sh spring fall  # start specific instances
#

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ $# -eq 0 ]]; then
    echo "==> Starting all instances ..."
    docker compose --profile '*' up -d
else
    PROFILES=()
    for name in "$@"; do
        PROFILES+=(--profile "$name")
    done
    echo "==> Starting: $* ..."
    docker compose "${PROFILES[@]}" up -d
fi
