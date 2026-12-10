#!/usr/bin/env bash
set -euo pipefail

# Usage: run-rujira-fin-gas.sh FIN_WASM SWAP_WASM OUTPUT_DIR [GO_BIN]
# RUJ_PERF_CASES selects comma-separated scenarios. See benchmarks/rujira-contract-gas/README.md.
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$repo/scripts/rujira-benchmark-common.sh"
fin_wasm="$(realpath "${1:?FIN Wasm required}")"
swap_wasm="$(realpath "${2:?THORChain Swap Wasm required}")"
output_dir="${3:?output directory required}"
go_bin="${4:-go}"
mkdir -p "$output_dir"
output_dir="$(realpath "$output_dir")"
require_empty_rujira_output_dir "$output_dir"
write_rujira_benchmark_metadata "$repo" "$output_dir" "$go_bin" "$fin_wasm" "$swap_wasm"
printf 'suite=fin\ncases=%s\n' "${RUJ_PERF_CASES:-all}" >> "$output_dir/metadata.txt"

cd "$repo/mainnet/thornode"
all_cases=(normal stress32 stress128 reverse reverse32 reverse128 swap-queue0 swap-queue9 swap-queue49 swap-reverse)
if [[ -n "${RUJ_PERF_CASES:-}" ]]; then
  IFS=, read -ra selected_cases <<< "$RUJ_PERF_CASES"
else
  selected_cases=("${all_cases[@]}")
fi
for name in "${selected_cases[@]}"; do
  direction=forward input=40000000000 extra=0 queue=0 lifecycle=0
  case "$name" in
    normal) input=20000000000 ;;
    stress32) extra=32 ;;
    stress128) extra=128 ;;
    reverse) direction=reverse input=8000000000 ;;
    reverse32) direction=reverse input=8000000000 extra=32 ;;
    reverse128) direction=reverse input=8000000000 extra=128 ;;
    swap-queue0) lifecycle=1 ;;
    swap-queue9) lifecycle=1 queue=9 ;;
    swap-queue49) lifecycle=1 queue=49 ;;
    swap-reverse) direction=reverse input=8000000000 lifecycle=1 ;;
    *) echo "Unknown FIN benchmark case: $name" >&2; exit 2 ;;
  esac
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
