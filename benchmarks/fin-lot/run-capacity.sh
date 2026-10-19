#!/usr/bin/env bash
set -euo pipefail
benchmark_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
contracts_dir="$(cd -- "$benchmark_dir/../../../rujira" && pwd)"
output_dir="${1:-$benchmark_dir/results}"
mkdir -p "$output_dir"
export CARGO_NET_OFFLINE="${CARGO_NET_OFFLINE:-true}"
export CARGO_PROFILE_RELEASE_OPT_LEVEL=3
export CARGO_PROFILE_RELEASE_DEBUG=false
cargo run --locked --release --manifest-path "$benchmark_dir/Cargo.toml" -- --capacity \
  > "$output_dir/capacity.csv" 2> "$output_dir/capacity.stderr"
python3 - "$benchmark_dir" "$contracts_dir" "$output_dir" <<'PY'
import csv, hashlib, json, os, pathlib, platform, subprocess, sys
benchmark, contracts, output = map(pathlib.Path, sys.argv[1:])
rows = list(csv.DictReader((output / "capacity.csv").open()))
assert len(rows) == 20
same = sum(row["sliced_value"] == row["reserve_value"] for row in rows)
def cmd(*args):
    return subprocess.check_output(args, text=True).strip()
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
record = {
    "benchmark": "FIN reserve upper-bound versus exhaustive sliced capacity; local Rust projection/counterleg comparison",
    "baseline_matcher_commit": "19df5f640a1b94c70a95f7c220a29960154d7e07",
    "production_capacity_commit": "a94875e6",
    "cases": 10,
    "objectives_per_case": ["fin", "total"],
    "identical_selected_surplus_rows": same,
    "sliced_capacity": "Remaining fixed/oracle pool principal plus floor of each executable RangeOffer slice",
    "reserve_capacity": "Remaining fixed/oracle pool principal plus floor of summed eligible raw range reserves; excludes fees, below-range_min and side-boundary reserves",
    "sampling": "3 coarse probes per direction, then 6 refinements around selected direction or 3 smaller scales per direction; at most12probes, strict amount quotes without legacy halving",
    "native_input_caps": {"btc-btc": 10000, "rune": 20000},
    "valuation": "2 RUNE atoms per BTC atom; fin excludes provider income, total adds projected native gross minus provider ask",
    "execution": "Rust Swapper and Snapshot projection; no WasmVM, native MsgDeposit delivery or realized-bank measurement; no timing claims",
    "range_loading": "Harness uses public Range::list; production streams the primary range map. Same reserve calculation; costs are not compared here.",
    "supporting_contracts_commit": cmd("git", "-C", str(contracts), "rev-parse", "HEAD"),
    "supporting_contracts_dirty": bool(cmd("git", "-C", str(contracts), "status", "--porcelain")),
    "baseline_sources_sha256": {path.name: digest(path) for path in sorted((benchmark / "sources").glob("*.rs"))},
    "harness_sources_sha256": {str(path.relative_to(benchmark)): digest(path) for path in [benchmark / "Cargo.toml", benchmark / "Cargo.lock", benchmark / "build.rs", benchmark / "src/main.rs", benchmark / "run-capacity.sh"]},
    "supporting_rust_sources_sha256": {str(path.relative_to(contracts)): digest(path) for directory in [contracts / "contracts/rujira-fin/src", contracts / "contracts/rujira-thorchain-arb/src", contracts / "packages/rujira-rs/src"] for path in sorted(directory.rglob("*.rs"))},
    "rustc": cmd("rustc", "--version"),
    "cargo": cmd("cargo", "--version"),
    "platform": platform.platform(),
    "profile": "native release opt-level=3 debug=false",
    "rustflags": os.environ.get("RUSTFLAGS", ""),
}
(output / "capacity-method.json").write_text(json.dumps(record, indent=2) + "\n")
print(f"Recorded {len(rows)} capacity comparisons; selected surplus identical in {same} rows")
PY
