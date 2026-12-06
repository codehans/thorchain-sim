#!/usr/bin/env bash
set -euo pipefail

# Usage: run-rujira-fin-gas.sh FIN_WASM SWAP_WASM OUTPUT_DIR [GO_BIN]
# RUJ_PERF_CASES selects comma-separated scenarios. See benchmarks/rujira-contract-gas/README.md.
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fin_wasm="$(realpath "${1:?FIN Wasm required}")"
swap_wasm="$(realpath "${2:?THORChain Swap Wasm required}")"
output_dir="${3:?output directory required}"
go_bin="${4:-go}"
mkdir -p "$output_dir"
output_dir="$(realpath "$output_dir")"
{
  echo "simulator_commit=$(git -c safe.directory="$repo" -C "$repo" rev-parse HEAD)"
  echo "go_version=$($go_bin version)"
  echo "legacy_locals=${RUJ_PERF_LEGACY_LOCALS:-0}"
  sha256sum "$fin_wasm" "$swap_wasm"
} > "$output_dir/metadata.txt"

cd "$repo/mainnet/thornode"
for spec in \
  normal:forward:20000000000:0:0:0 \
  stress32:forward:40000000000:32:0:0 \
  stress128:forward:40000000000:128:0:0 \
  reverse:reverse:8000000000:0:0:0 \
  reverse32:reverse:8000000000:32:0:0 \
  reverse128:reverse:8000000000:128:0:0 \
  swap-queue0:forward:40000000000:0:0:1 \
  swap-queue9:forward:40000000000:0:9:1 \
  swap-queue49:forward:40000000000:0:49:1 \
  swap-reverse:reverse:8000000000:0:0:1; do
  IFS=: read -r name direction input extra queue lifecycle <<< "$spec"
  if [[ -n "${RUJ_PERF_CASES:-}" && ",${RUJ_PERF_CASES}," != *",${name},"* ]]; then
    continue
  fi
  RUJ_PERF_DIRECTION="$direction" \
  RUJ_PERF_INPUT="$input" \
  RUJ_PERF_EXTRA_ORDERS="$extra" \
  RUJ_PERF_QUEUE_ENTRIES="$queue" \
  RUJ_PERF_LIFECYCLE="$lifecycle" \
  RUJ_PERF_FIN_WASM="$fin_wasm" \
  RUJ_PERF_SWAP_WASM="$swap_wasm" \
    "$go_bin" test -count=1 -tags mainnet -run '^TestMixedFINLiquidityGas$' -v ./app \
    > "$output_dir/$name.log" 2>&1
  grep -E 'MIXED_FIN|MIXED_SWAP' "$output_dir/$name.log"
done
