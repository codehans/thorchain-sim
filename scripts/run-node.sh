#!/usr/bin/env bash
set -euo pipefail
sim_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
exec python3 "$sim_root/scripts/configured.py" run -- "$@"
