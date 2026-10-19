#!/usr/bin/env bash
set -euo pipefail
sim_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
sim_profile=${RUJIRA_SIM_PROFILE:-mainnet}
sim_node_home=${RUJIRA_SIM_HOME:-"$sim_root/.data/$sim_profile/node"}
sim_binary="$sim_root/bin/thornode-sim-mainnet"
if [[ "$sim_profile" == develop ]]; then sim_binary="$sim_root/bin/thornode-sim"; fi
if [[ ! -f "$sim_node_home/config/genesis.json" ]]; then
  echo "No prepared node home at $sim_node_home. Restore a trusted THORChain snapshot there first; see README.md." >&2
  exit 1
fi
exec "$sim_binary" start --home "$sim_node_home" --sim-enable \
  --sim-cache-dir "$sim_root/.data/$sim_profile/wasm-cache" \
  --rpc.laddr tcp://127.0.0.1:26657 --api.enable=false --grpc.enable=false --ebifrost.enable=false "$@"
