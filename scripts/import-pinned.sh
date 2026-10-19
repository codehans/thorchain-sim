#!/usr/bin/env bash
# Export pristine sources beside this working fork, for reviewing/rebasing updates.
set -euo pipefail
if [[ $# != 2 ]]; then
  echo "Usage: $0 /path/to/thornode-checkout /new/pristine-output-directory" >&2
  exit 1
fi
sim_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source_checkout=$1
output_dir=$2
if [[ -e "$output_dir" ]]; then echo "Output directory must not exist: $output_dir" >&2; exit 1; fi
pinned_commit=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["thornode"]["commit"])' "$sim_root/UPSTREAM.json")
mkdir -p "$output_dir/thornode" "$output_dir/wasmd"
git -C "$source_checkout" archive "$pinned_commit" | tar -x -C "$output_dir/thornode"
# The running fork replaces wasmd; locate its pinned pristine module explicitly.
module_cache=$(go env GOMODCACHE)
pristine_wasmd="$module_cache/github.com/!cosm!wasm/wasmd@v0.54.10"
if [[ ! -d "$pristine_wasmd" ]]; then
  (cd "$sim_root/wasmd" && go mod download github.com/CosmWasm/wasmd@v0.54.10)
fi
cp -R "$pristine_wasmd/." "$output_dir/wasmd/"
chmod -R u+w "$output_dir/wasmd"
cp "$sim_root/UPSTREAM.json" "$output_dir/UPSTREAM.json"
echo "Pristine pinned sources exported to $output_dir. Existing fork patches remain untouched."
