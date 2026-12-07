#!/usr/bin/env bash

require_empty_rujira_output_dir() {
  local output_dir="$1"
  if [[ -n "$(find "$output_dir" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
    echo "Benchmark output directory must be empty: $output_dir" >&2
    return 2
  fi
}

write_rujira_benchmark_metadata() {
  local repo="$1" output_dir="$2" go_bin="$3"
  shift 3
  {
    echo "simulator_commit=$(git -c safe.directory="$repo" -C "$repo" rev-parse HEAD)"
    echo "go_version=$(cd "$repo/mainnet/thornode" && "$go_bin" version)"
    echo "legacy_locals=${RUJ_PERF_LEGACY_LOCALS:-0}"
    sha256sum "$@"
  } > "$output_dir/metadata.txt"
}
