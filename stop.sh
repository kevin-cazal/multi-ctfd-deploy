#!/usr/bin/env bash
#
# stop.sh — Stop CTFd instances.
#
# Usage:
#   ./stop.sh              # stop all instances
#   ./stop.sh spring fall  # stop specific instances
#

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ $# -eq 0 ]]; then
    echo "==> Stopping all instances ..."
    docker compose --profile '*' down
else
    PROFILES=()
    for name in "$@"; do
        PROFILES+=(--profile "$name")
    done
    echo "==> Stopping: $* ..."
    docker compose "${PROFILES[@]}" down
fi
