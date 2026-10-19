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
    return [job.get("error", "") for job in run["scheduled"]]

def outcome(run):
    return {key: run.get(key) for key in ("balances", "query_results", "queue_before", "queue_after")}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="Corpus file prefix")
    parser.add_argument("after", type=Path, help="Corpus file prefix")
    parser.add_argument("--before-wasm", type=Path, required=True)
    parser.add_argument("--after-wasm", type=Path, required=True)
    parser.add_argument("--fin-wasm", type=Path, required=True)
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
            if left.get("queue_before") != right.get("queue_before"):
                raise SystemExit(f"{name}: input queue changed")
            if outcome(left) != outcome(right) or errors(left) != errors(right):
                newly_completed = args.allow_newly_completed and any("Wasm engine function execution" in e for e in errors(left)) and not any(errors(right))
                if not newly_completed:
                    raise SystemExit(f"{name}: execution outcomes changed")
                status = "baseline_exhausted_gas_optimized_completed"
            if outcome(left) != outcome(before[0]) or outcome(right) != outcome(after[0]):
                raise SystemExit(f"{name}: a repeated snapshot changed its execution outcome")
        a, b = before[0], after[0]
        rows.append({"scenario": name, "repeats": len(before), "outcome": status,
                     "before_scheduled_gas": a["scheduled_gas_used"], "after_scheduled_gas": b["scheduled_gas_used"],
                     "scheduled_gas_reduction_percent": round(100 * (1 - b["scheduled_gas_used"] / a["scheduled_gas_used"]), 3),
                     "before_warm_endblock_ms": warm_ms(before), "after_warm_endblock_ms": warm_ms(after),
                     "before_errors": errors(a), "after_errors": errors(b)})
    report = {"profile": "mainnet v3.20.3 b08d81f79275093b0fcb753e0d68ff1c16c51cb8",
              "fixture": "app/simulation_rujira_test.go; synthetic funded native state, actual FIN and arb WASM, actual release scheduler and both swap queues",
              "timing": "Median excluding the first request. Execution includes native EndBlock; preparation/override compilation is separately measured. Timings are machine-dependent; SDK gas is deterministic.",
              "artifacts": {label: {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size} for label, path in (("before_arb", args.before_wasm), ("after_arb", args.after_wasm), ("fin", args.fin_wasm))},
              "scenarios": rows}
    encoded = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded)
    print(encoded, end="")

if __name__ == "__main__":
    main()
