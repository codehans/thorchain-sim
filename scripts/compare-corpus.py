#!/usr/bin/env python3
"""Compare real-WASM replay corpus outcomes and scheduled gas between builds."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics

def warm_ms(runs):
    warm = runs[1:] or runs
    return round(statistics.median(r["execution_nanos"] for r in warm) / 1e6, 3)

def errors(run):
    return [job.get("error", "") for job in run.get("scheduled", [])]

def outcome(run):
    return {key: run.get(key) for key in ("balances", "query_results", "queue_before", "queue_after")}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="Corpus file prefix")
    parser.add_argument("after", type=Path, help="Corpus file prefix")
    parser.add_argument("--before-wasm", type=Path, required=True)
    parser.add_argument("--after-wasm", type=Path, required=True)
    parser.add_argument("--fin-wasm", type=Path, required=True, help="After FIN artifact; also before unless --before-fin-wasm is supplied")
    parser.add_argument("--before-fin-wasm", type=Path)
    parser.add_argument("--profile", choices=("mainnet", "develop"), default="mainnet")
    parser.add_argument("--allow-newly-completed", action="store_true", help="Accept a baseline gas exhaustion that the optimized build successfully completes")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    files = sorted(args.before.parent.glob(args.before.name + ".*.json"))
    if not files:
        raise SystemExit("No before corpus files")
    rows = []
    for source in files:
        name = source.name[len(args.before.name) + 1:-5]
        target = args.after.parent / (args.after.name + "." + name + ".json")
        before, after = json.loads(source.read_text()), json.loads(target.read_text())
        if len(before) != len(after) or not before:
            raise SystemExit(f"{name}: repeat counts differ or are empty")
        status = "identical"
        for left, right in zip(before, after):
            if any(left.get(key) != right.get(key) for key in ("snapshot_height", "execution_height", "block_time")):
                raise SystemExit(f"{name}: scenario height or time changed")
            if left.get("queue_before") != right.get("queue_before"):
                raise SystemExit(f"{name}: input queue changed")
            if outcome(left) != outcome(right) or errors(left) != errors(right):
                newly_completed = args.allow_newly_completed and any(job.get("error") and job.get("gas_used", 0) >= 2_000_000 for job in left.get("scheduled", [])) and not any(errors(right))
                if not newly_completed:
                    raise SystemExit(f"{name}: execution outcomes changed")
                status = "baseline_exhausted_gas_optimized_completed"
            sequence = len({r["snapshot_height"] for r in before}) > 1
            if not sequence and (outcome(left) != outcome(before[0]) or outcome(right) != outcome(after[0])):
                raise SystemExit(f"{name}: a repeated snapshot changed its execution outcome")
        a, b = before[0], after[0]
        before_gas = sum(r["scheduled_gas_used"] for r in before) if sequence else a["scheduled_gas_used"]
        after_gas = sum(r["scheduled_gas_used"] for r in after) if sequence else b["scheduled_gas_used"]
        rows.append({"scenario": name, "repeats": 1 if sequence else len(before), "sequence_steps": len(before) if sequence else None, "outcome": status,
                     "before_scheduled_gas": before_gas, "after_scheduled_gas": after_gas,
                     "scheduled_gas_reduction_percent": round(100 * (1 - after_gas / before_gas), 3) if before_gas else None,
                     "before_warm_endblock_ms": None if sequence else warm_ms(before), "after_warm_endblock_ms": None if sequence else warm_ms(after),
                     "before_sequence_endblock_ms": round(sum(r["execution_nanos"] for r in before)/1e6,3) if sequence else None,
                     "after_sequence_endblock_ms": round(sum(r["execution_nanos"] for r in after)/1e6,3) if sequence else None,
                     "before_errors": errors(a), "after_errors": errors(b)})
    report = {"profile": "mainnet v3.21.0 4fe4e93ce02737daccd1b36255d36e83f953d74b" if args.profile == "mainnet" else "develop 0cfb286dda9ebe202cae378a51347806cfe2e088",
              "fixture": "app/simulation_rujira_test.go; synthetic funded native state, actual FIN and arb WASM, actual release scheduler and both swap queues",
              "timing": "Median excluding the first request. Execution includes native EndBlock; preparation/override compilation is separately measured. Timings are machine-dependent; SDK gas is deterministic.",
              "artifacts": {label: {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size} for label, path in (("before_arb", args.before_wasm), ("after_arb", args.after_wasm), ("before_fin", args.before_fin_wasm or args.fin_wasm), ("after_fin", args.fin_wasm))},
              "scenarios": rows}
    encoded = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded)
    print(encoded, end="")

if __name__ == "__main__":
    main()
