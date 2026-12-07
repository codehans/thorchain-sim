#!/usr/bin/env bash
set -euo pipefail

# Usage: run-rujira-ghost-gas.sh ACCOUNT_WASM VAULT_WASM CREDIT_WASM OUTPUT_DIR [GO_BIN] [FIN_WASM]
# RUJ_GHOST_CASES selects comma-separated scenarios. See benchmarks/rujira-contract-gas/README.md.
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$repo/scripts/rujira-benchmark-common.sh"
account_wasm="$(realpath "${1:?Ghost Account Wasm required}")"
vault_wasm="$(realpath "${2:?Ghost Vault Wasm required}")"
credit_wasm="$(realpath "${3:?Ghost Credit Wasm required}")"
output_dir="${4:?output directory required}"
go_bin="${5:-go}"
fin_wasm="${6:-}"
if [[ -n "$fin_wasm" ]]; then fin_wasm="$(realpath "$fin_wasm")"; fi
mkdir -p "$output_dir"
output_dir="$(realpath "$output_dir")"
require_empty_rujira_output_dir "$output_dir"
wasm_files=("$account_wasm" "$vault_wasm" "$credit_wasm")
if [[ -n "$fin_wasm" ]]; then wasm_files+=("$fin_wasm"); fi
write_rujira_benchmark_metadata "$repo" "$output_dir" "$go_bin" "${wasm_files[@]}"
printf 'suite=ghost\ncases=%s\n' "${RUJ_GHOST_CASES:-all}" >> "$output_dir/metadata.txt"

cd "$repo/mainnet/thornode"
RUJ_GHOST_ACCOUNT_WASM="$account_wasm" \
RUJ_GHOST_VAULT_WASM="$vault_wasm" \
RUJ_GHOST_CREDIT_WASM="$credit_wasm" \
RUJ_GHOST_FIN_WASM="$fin_wasm" \
  "$go_bin" test -count=1 -tags mainnet -run '^TestGhostGas$' -v ./app \
  > "$output_dir/all.log" 2>&1
grep -E 'GHOST_GAS|GHOST_OUTCOME' "$output_dir/all.log"
