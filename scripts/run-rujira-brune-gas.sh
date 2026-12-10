#!/usr/bin/env bash
set -euo pipefail

# Usage: run-rujira-brune-gas.sh BRUNE_WASM FIN_WASM OUTPUT_DIR [GO_BIN]
# RUJ_BRUNE_CASES selects comma-separated scenarios.
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$repo/scripts/rujira-benchmark-common.sh"
brune_wasm="$(realpath "${1:?bRUNE Wasm required}")"
fin_wasm="$(realpath "${2:?FIN Wasm required}")"
output_dir="${3:?output directory required}"
go_bin="${4:-go}"
mkdir -p "$output_dir"
output_dir="$(realpath "$output_dir")"
require_empty_rujira_output_dir "$output_dir"
write_rujira_benchmark_metadata "$repo" "$output_dir" "$go_bin" "$brune_wasm" "$fin_wasm"
printf 'suite=brune\ncases=%s\n' "${RUJ_BRUNE_CASES:-all}" >> "$output_dir/metadata.txt"

cd "$repo/mainnet/thornode"
RUJ_BRUNE_WASM="$brune_wasm" RUJ_BRUNE_FIN_WASM="$fin_wasm" \
  "$go_bin" test -count=1 -tags mainnet -run '^TestBruneGas$' -v ./app \
  > "$output_dir/all.log" 2>&1
grep -E 'BRUNE_GAS|BRUNE_OUTCOME' "$output_dir/all.log"
