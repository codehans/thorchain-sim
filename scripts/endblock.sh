#!/usr/bin/env bash
set -euo pipefail
sim_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
sim_binary="$sim_root/bin/thornode-sim-mainnet"
if [[ "${RUJIRA_SIM_PROFILE:-mainnet}" == develop ]]; then sim_binary="$sim_root/bin/thornode-sim"; fi
exec "$sim_binary" sim endblock --home "$sim_root/.data/client" --node "${RUJIRA_SIM_RPC:-tcp://127.0.0.1:26657}" "$@"
