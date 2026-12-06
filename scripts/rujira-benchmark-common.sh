#!/usr/bin/env bash

write_rujira_benchmark_metadata() {
  local repo="$1" output_dir="$2" go_bin="$3"
  shift 3
  {
    echo "simulator_commit=$(git -c safe.directory="$repo" -C "$repo" rev-parse HEAD)"
    echo "go_version=$("$go_bin" version)"
    echo "legacy_locals=${RUJ_PERF_LEGACY_LOCALS:-0}"
    sha256sum "$@"
  } > "$output_dir/metadata.txt"
}
