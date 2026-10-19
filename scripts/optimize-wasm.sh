#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 2 ]]; then echo "Usage: $0 /input.wasm /new/output.wasm" >&2; exit 1; fi
sim_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
sim_wasm_opt=${WASM_OPT:-"$sim_root/.data/tools/binaryen-version_123/bin/wasm-opt"}
if [[ ! -x "$sim_wasm_opt" ]]; then echo "Set WASM_OPT to Binaryen version 123's wasm-opt; see README.md." >&2; exit 1; fi
if [[ -e "$2" ]]; then echo "Choose a new output path; the input/baseline is preserved." >&2; exit 1; fi
if [[ "$($sim_wasm_opt --version)" != "wasm-opt version 123 (version_123)" ]]; then echo "Expected pinned Binaryen version 123." >&2; exit 1; fi
exec "$sim_wasm_opt" -Oz "$1" -o "$2"
