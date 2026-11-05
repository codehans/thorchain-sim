#!/usr/bin/env bash
set -euo pipefail
sim_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
contracts_root=${1:-"$sim_root/../rujira"}
bench_dir=$(mktemp -d "$sim_root/.data/develop-kv.XXXXXX")
cd "$sim_root"
make check-upstream
scripts/build-arb-candidate.sh "$contracts_root" "$bench_dir/direct.wasm" native-kv
scripts/build-arb-candidate.sh "$contracts_root" "$bench_dir/control.wasm"
scripts/build-arb-candidate.sh "$contracts_root" "$bench_dir/profile.wasm" kv-profile
export GOTOOLCHAIN=go1.26.10
export RUJIRA_FIN_WASM="$contracts_root/artifacts/arb/rujira_fin.wasm"
export RUJIRA_QUEUE_PREFIX=1 RUJIRA_PREPARED_FACTS=1 RUJIRA_PREPARED_FEE_GUARDS=1
for candidate in control direct; do
  RUJIRA_ARB_WASM="$bench_dir/$candidate.wasm" RUJIRA_PREPARED_RESULT="$bench_dir/$candidate" \
    go test -C thornode -tags mainnet \
    -ldflags '-X gitlab.com/thorchain/thornode/v3/constants.Version=3.22.0' \
    ./app -run '^TestSimulationPrepared' -count=1 -json > "$bench_dir/$candidate-tests.jsonl"
done
RUJIRA_KV_PROFILE_WASM="$bench_dir/profile.wasm" RUJIRA_PREPARED_RESULT="$bench_dir/profile" \
  go test -C thornode -tags mainnet \
  -ldflags '-X gitlab.com/thorchain/thornode/v3/constants.Version=3.22.0' \
  ./app -run '^TestSimulationDirectKV' -count=1 -v > "$bench_dir/profile-tests.log"
echo "Discarded synthetic-state results: $bench_dir"
