#!/usr/bin/env bash
set -euo pipefail

# Usage: run-rujira-ghost-gas.sh ACCOUNT_WASM VAULT_WASM CREDIT_WASM OUTPUT_DIR [GO_BIN] [FIN_WASM]
# RUJ_GHOST_CASES selects comma-separated scenarios. See benchmarks/rujira-contract-gas/README.md.
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
account_wasm="$(realpath "${1:?Ghost Account Wasm required}")"
vault_wasm="$(realpath "${2:?Ghost Vault Wasm required}")"
credit_wasm="$(realpath "${3:?Ghost Credit Wasm required}")"
output_dir="${4:?output directory required}"
go_bin="${5:-go}"
fin_wasm="${6:-}"
if [[ -n "$fin_wasm" ]]; then fin_wasm="$(realpath "$fin_wasm")"; fi
mkdir -p "$output_dir"
output_dir="$(realpath "$output_dir")"
{
  echo "simulator_commit=$(git -c safe.directory="$repo" -C "$repo" rev-parse HEAD)"
  echo "go_version=$($go_bin version)"
  echo "legacy_locals=${RUJ_PERF_LEGACY_LOCALS:-0}"
  sha256sum "$account_wasm" "$vault_wasm" "$credit_wasm"
  if [[ -n "$fin_wasm" ]]; then sha256sum "$fin_wasm"; fi
} > "$output_dir/metadata.txt"

cd "$repo/mainnet/thornode"
RUJ_GHOST_ACCOUNT_WASM="$account_wasm" \
RUJ_GHOST_VAULT_WASM="$vault_wasm" \
RUJ_GHOST_CREDIT_WASM="$credit_wasm" \
RUJ_GHOST_FIN_WASM="$fin_wasm" \
  "$go_bin" test -count=1 -tags mainnet -run '^TestGhostGas$' -v ./app \
  > "$output_dir/all.log" 2>&1
grep 'GHOST_GAS' "$output_dir/all.log"
