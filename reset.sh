#!/usr/bin/env bash
#
# reset.sh — Stop all containers and wipe instance data.
#
# Usage:
#   ./reset.sh            # reset all instances
#   ./reset.sh spring     # reset only the "spring" instance
#

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ $# -eq 0 ]]; then
    echo "==> Stopping all containers ..."
    docker compose --profile '*' down

    echo "==> Removing all instance data (.data/) ..."
    rm -rf .data/

    echo "==> Done. All instances reset."
else
    for name in "$@"; do
        echo "==> Stopping ctfd-${name} ..."
        docker compose --profile "$name" down

        echo "==> Removing .data/${name}/ ..."
        rm -rf ".data/${name}/"

        echo "==> Done. Instance '${name}' reset."
    done
fi
