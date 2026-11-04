#!/usr/bin/env bash
set -euo pipefail
if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "Usage: $0 CONTRACTS_DIRECTORY NEW_OUTPUT.wasm [EXPERIMENTAL_FEATURES]" >&2
  exit 1
fi
sim_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
contracts_root=$(cd -- "$1" && pwd)
candidate_output=$2
if [[ -e "$candidate_output" ]]; then echo "Choose a new output path." >&2; exit 1; fi
candidate_cargo=$(rustup which --toolchain 1.81.0 cargo)
candidate_bin=$(dirname -- "$candidate_cargo")
candidate_cache=${CARGO_HOME:-"$HOME/.cargo"}
candidate_cache=$(cd -- "$candidate_cache" && pwd)
candidate_flags="--remap-path-prefix=$HOME=/local --remap-path-prefix=$contracts_root=/code --remap-path-prefix=$candidate_cache=/cargo"
if [[ $# == 3 ]]; then set -- --features "$3"; else set --; fi
PATH="$candidate_bin:$PATH" CARGO_HOME="$candidate_cache" RUSTFLAGS="$candidate_flags" \
  "$candidate_cargo" build --manifest-path "$contracts_root/Cargo.toml" \
  -p rujira-thorchain-arb --lib --profile wasm --target wasm32-unknown-unknown --locked --offline "$@"
"$sim_root/scripts/optimize-wasm.sh" \
  "$contracts_root/target/wasm32-unknown-unknown/wasm/rujira_thorchain_arb.wasm" "$candidate_output"
