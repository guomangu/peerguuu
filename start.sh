#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"

if [[ "${1:-}" == "--service" ]]; then
    exec python3 -B "$PROJECT_DIR/peerguuu.py" service
fi

if [[ $# -ne 0 ]]; then
    printf 'Usage: %s [no arguments]\n' "$0" >&2
    exit 2
fi

exec python3 -B "$PROJECT_DIR/peerguuu.py" install-service
