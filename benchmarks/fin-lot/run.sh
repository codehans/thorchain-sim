#!/usr/bin/env bash
set -euo pipefail
benchmark_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
contracts_dir="$(cd -- "$benchmark_dir/../../../rujira" && pwd)"
output_dir="${1:-$benchmark_dir/results}"
mkdir -p "$output_dir"
export CARGO_NET_OFFLINE="${CARGO_NET_OFFLINE:-true}"
export CARGO_PROFILE_RELEASE_OPT_LEVEL=3
export CARGO_PROFILE_RELEASE_DEBUG=false
cargo run --locked --release --manifest-path "$benchmark_dir/Cargo.toml" \
  > "$output_dir/selection.csv" 2> "$output_dir/run.stderr"
python3 - "$benchmark_dir" "$contracts_dir" "$output_dir" <<'PY'
import csv, hashlib, json, os, pathlib, platform, subprocess, sys
benchmark, contracts, output = map(pathlib.Path, sys.argv[1:])
lines = (output / "run.stderr").read_text().splitlines()
controls = [line.removeprefix("control,") for line in lines if line.startswith("control,")]
(output / "normal-makers.csv").write_text("\n".join(controls) + "\n")
with (output / "normal-makers.csv").open() as stream:
    pairs = {}
    for row in csv.DictReader(stream):
        pairs.setdefault(row["case"], []).append(row)
for case, rows in pairs.items():
    assert len(rows) == 2, (case, rows)
    for field in ["fin_surplus", "gets", "iterator_rows", "writes", "provider_queries", "projection_passes"]:
        assert rows[0][field] == rows[1][field], (case, field)
def cmd(*args):
    return subprocess.check_output(args, text=True).strip()
source_hashes = {}
for directory in [contracts / "contracts/rujira-fin/src", contracts / "contracts/rujira-thorchain-arb/src", contracts / "packages/rujira-rs/src"]:
    for path in sorted(directory.rglob("*.rs")):
        source_hashes[str(path.relative_to(contracts))] = hashlib.sha256(path.read_bytes()).hexdigest()
record = {
    "benchmark": "FIN local counterleg/projection microcorpus; FIN-only surplus",
    "baseline_commit": "19df5f640a1b94c70a95f7c220a29960154d7e07",
    "baseline_sources_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted((benchmark / "sources").glob("*.rs"))},
    "harness_sources_sha256": {str(path.relative_to(benchmark)): hashlib.sha256(path.read_bytes()).hexdigest() for path in [benchmark / "Cargo.toml", benchmark / "Cargo.lock", benchmark / "build.rs", benchmark / "run.sh", benchmark / "src/main.rs"]},
    "supporting_contracts_commit": cmd("git", "-C", str(contracts), "rev-parse", "HEAD"),
    "supporting_contracts_dirty": bool(cmd("git", "-C", str(contracts), "status", "--porcelain")),
    "supporting_rust_sources_sha256": source_hashes,
    "rustc": cmd("rustc", "--version"),
    "cargo": cmd("cargo", "--version"),
    "platform": platform.platform(),
    "machine": platform.machine(),
    "profile": "native cargo --release; opt-level=3; debug=false; no Wasm or native module execution",
    "rustflags": os.environ.get("RUSTFLAGS", ""),
    "encoded_rustflags": os.environ.get("CARGO_ENCODED_RUSTFLAGS", ""),
    "samples": "all reported timing columns: median of seven warm repeats; fixture/storage-copy setup excluded",
    "dense_reference": "100 evenly spaced input caps per direction, 200 probes; not exhaustive integer search",
    "bounds": "g3: three geometric sizes per direction; g3_refined: six additional probes around winning direction, deduplicated",
    "valuation": "2 RUNE atoms per BTC atom, native pre-state pool ratio; provider fee and reserve excluded from FIN-only scores",
}
(output / "method.json").write_text(json.dumps(record, indent=2) + "\n")
print(f"Recorded {len(pairs)} corpus cases in {output}")
PY
