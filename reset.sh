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

# Data dirs may be root-owned (containers run as uid 0).
# Use a container to remove them reliably without sudo.
_rm_data() {
    local dir="$1"
    if [[ -d "$dir" ]]; then
        docker run --rm -v "$(pwd)/$dir:/mnt/target" alpine sh -c 'rm -rf /mnt/target/*'
        rm -rf "$dir"
    fi
}

if [[ $# -eq 0 ]]; then
    echo "==> Stopping all containers ..."
    docker compose --profile '*' down

    echo "==> Removing all instance data (.data/) ..."
    _rm_data .data

    echo "==> Done. All instances reset."
else
    for name in "$@"; do
        echo "==> Stopping ctfd-${name} ..."
        docker compose --profile "$name" down

        echo "==> Removing .data/${name}/ ..."
        _rm_data ".data/${name}"

        echo "==> Done. Instance '${name}' reset."
    done
fi
