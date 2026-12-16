#!/usr/bin/env python3
"""Measure FIN execution and full book queries on a configured THORNode."""
import argparse
import datetime
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import tempfile

import arb
import legacy_upload

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fin_gas_test.go"
OPS_FIXTURE = HERE / "fin_ops_test.go"
SUSTAINED_FIXTURE = HERE / "fin_sustained_test.go"
CASES = ([f"ccl-{n}" for n in (2, 10, 50, 100, 200)]
         + ["arb-idle", "arb-cross", "book-20", "book-100", "book-255"]
         + [f"small-{n}" for n in (1, 32, 128, 255)] + ["maker-false", "maker-true"])
OPS_CASES = (
    [f"limit-{action}" for action in ("create", "amend", "partial-fill", "claim", "cancel")]
    + [f"tracking-{action}-{n}" for action in ("book", "fill") for n in (1, 10, 50, 100)]
    + [f"range-{action}" for action in ("create", "deposit", "claim", "withdraw", "close")]
    + [f"batch-{action}-{n}" for action in ("place", "update") for n in (1, 10, 25, 50)]
)
SUSTAINED_CASES = ["sustained-normal", "sustained-busy"]


def label(case):
    if case.startswith("sustained-"):
        return "Sustained FIN workload, " + case.split("-", 1)[1]
    kind, size = case.split("-", 1)
    if kind in ("limit", "range"):
        return f"{'Limit order' if kind == 'limit' else 'CCL range'}, {size.replace('-', ' ')}"
    if kind in ("tracking", "batch"):
        action, n = size.split("-")
        name = "Tracking order" if kind == "tracking" else "Order batch"
        return f"{name}, {action} ({n})"
    if kind == "arb":
        return "Internal arbitrage, " + ("crossed" if size == "cross" else "idle")
    if kind == "maker":
        return "Swap maker " + ("enabled" if size == "true" else "disabled")
    if kind == "ccl":
        return f"{size} overlapping CCL positions"
    return ("Book query" if kind == "book" else "Small swap") + f", {size} per side"


def parse(log, cases=CASES):
    rows = {}
    for line in log.splitlines():
        if "FIN_GAS " not in line:
            continue
        row = json.loads(line.split("FIN_GAS ", 1)[1])
        case = row.pop("case")
        if case in rows or case not in cases:
            raise ValueError(f"{case}: duplicate or unknown result")
        if not 0 < row["gas"] <= row["limit"] or len(row["times_ns"]) != 10 or min(row["times_ns"]) <= 0:
            raise ValueError(f"{case}: invalid gas or incomplete timings")
        kind, size = case.split("-", 1)
        outcome = row["outcome"]
        if kind == "book":
            if outcome["base"] != int(size) or outcome["quote"] != int(size) or not outcome["sha256"]:
                raise ValueError(f"{case}: incomplete book")
        elif kind == "ccl":
            if outcome["positions"] != int(size) or not outcome["lp_sha256"]:
                raise ValueError(f"{case}: incomplete LP evidence")
        elif kind == "arb":
            if (outcome["arbs"] > 0) != (size == "cross"):
                raise ValueError(f"{case}: wrong arbitrage activity")
        elif kind in ("tracking", "batch"):
            action, n = size.split("-")
            key = {"book": "tracking_levels", "fill": "filled_orders",
                   "place": "orders", "update": "orders"}[action]
            if outcome.get(key) != int(n):
                raise ValueError(f"{case}: missing measured orders")
        elif kind == "sustained":
            expected = {"normal": {"buy": 12, "sell": 12, "order": 12, "range": 6},
                        "busy": {"buy": 24, "sell": 24, "order": 12, "range": 6}}[size]
            blocks = outcome.get("block_gas")
            if (outcome.get("blocks") != 12 or outcome.get("counts") != expected
                    or not isinstance(blocks, list) or len(blocks) != 12
                    or any(not isinstance(n, int) or n <= 0 for n in blocks)
                    or sum(blocks) != row["gas"]
                    or max(blocks) != outcome.get("peak_block_gas")
                    or not 0 < outcome.get("peak_tx_gas", 0) <= max(blocks)
                    or not outcome.get("ranges_sha256")
                    or len(outcome.get("ranges", [])) != (20 if size == "busy" else 2)
                    or outcome.get("maker_quote_available") is not True
                    or set(outcome.get("balances", {})) != {"buyer", "seller", "asker", "bidder", "lp", "fin", "fees", "swap_maker"}):
                raise ValueError(f"{case}: incomplete sustained workload")
        rows[case] = row
    if set(rows) != set(cases):
        raise ValueError(f"incomplete FIN workload: {sorted(set(cases) - set(rows))}")
    if "small-1" not in rows:
        return rows
    # Identical fixed order at the touch. No deeper order or maker should fill.
    reference = rows["small-1"]["outcome"]
    for case in cases:
        if case.startswith(("small-", "maker-")):
            out = rows[case]["outcome"]
            if (out["spent"] <= 0 or out["received"] <= 0 or out["trades"] != 1
                    or (out["maker_queries"] > 0) != (case == "maker-true")
                    or any(out[k] != reference[k] for k in ("spent", "received", "trades", "fee_balance"))):
                raise ValueError(f"{case}: fixed-order control mismatch")
    return rows


def combine(first, second, cases=CASES):
    results = {}
    for case in cases:
        a, b = first[case], second[case]
        if any(a[k] != b[k] for k in ("gas", "limit", "outcome")):
            raise ValueError(f"{case}: repeated gas or outcome changed")
        times = sorted(a["times_ns"] + b["times_ns"])
        results[case] = {"gas": a["gas"], "limit": a["limit"], "outcome": a["outcome"],
                         "median_ms": statistics.median(times) / 1e6,
                         "p95_ms": times[math.ceil(0.95 * len(times)) - 1] / 1e6}
    return results


def measure(binary, node, inputs, dest, test, cases):
    dest.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("RUJ_PERF_")}
    env.update({f"RUJ_PERF_{name.upper()}_WASM": path for name, path in inputs.items()})
    runs = []
    for attempt in (1, 2):
        path = dest / f"run-{attempt}.log"
        with path.open("w") as stream:
            result = subprocess.run([str(binary), "-test.v", f"-test.run=^{test}$"],
                                    env=env, cwd=node / "app", stdout=stream, stderr=subprocess.STDOUT)
        log = path.read_text()
        if result.returncode or f"--- PASS: {test} " not in log or "--- SKIP:" in log:
            raise SystemExit(f"Failed or skipped FIN benchmark. See {path}")
        runs.append(parse(log, cases))
    results = combine(*runs, cases)
    arb.save(dest / "results.json", results)
    print(f"{dest.name}: {len(results)} FIN cases matched twice.", flush=True)
    return results


def compare(baseline, candidate, meta, dest, cases=CASES):
    report = {}
    scope = ("Each row sums FIN transactions over 12 successive heights; setup and final state reads "
             "are excluded. Peak block and peak transaction gas are in comparison.json. "
             if cases == SUSTAINED_CASES else
             "Each row is a single operation, including internal reads. Book timings exclude API and network overhead. ")
    lines = [f"# FIN performance on THORNode {meta['node_version']}", "",
             f"**Baseline** · {meta['artifacts']['baseline']['source']}", "",
             f"**Comparison** · {meta['artifacts']['candidate']['source']}", "",
             "SDK gas and local warm timings (20 samples per build). " + scope +
             "See [build pins](metadata.json) and [recorded outcomes](comparison.json).", "",
             "| Case | Baseline gas | Comparison gas | Change | Baseline median / p95 (ms) | "
             "Comparison median / p95 (ms) | Outcome |", "| --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for case in cases:
        a, b = baseline[case], candidate[case]
        # Sustained profiles record resource telemetry beside the economic
        # outcome. A gas change alone must not be called a changed payout.
        ignored = {"block_gas", "peak_block_gas", "peak_tx_gas"} if case.startswith("sustained-") else set()
        economic = lambda row: {k: v for k, v in row["outcome"].items() if k not in ignored}
        same = economic(a) == economic(b)
        delta = round(100 * (b["gas"] - a["gas"]) / a["gas"], 3) if same else None
        report[case] = {"baseline": a, "candidate": b, "gas_change_pct": delta, "changed_outcome": not same}
        change = ("0%" if not delta else f"{delta:+.3f}%") if same else "—"
        timing = [f"{r['median_ms']:.3f} / {r['p95_ms']:.3f}" for r in (a, b)]
        lines.append(f"| {label(case)} | {a['gas']:,} | {b['gas']:,} | {change} | {timing[0]} | {timing[1]} | "
                     f"{'Same' if same else 'Review'} |")
    arb.save(dest / "comparison.json", report)
    (dest / "comparison.md").write_text("\n".join(lines) + "\n")
    print(f"Results in {dest}")
    if any(row["changed_outcome"] for row in report.values()):
        print("Review changed FIN outcomes before comparing gas.")
        raise SystemExit(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--suite", choices=("scaling", "operations", "sustained"), default="scaling")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    operations = args.suite == "operations"
    sustained = args.suite == "sustained"
    cases = SUSTAINED_CASES if sustained else OPS_CASES if operations else CASES
    test = "TestRujiraFINSustained" if sustained else "TestRujiraFINOperations" if operations else "TestRujiraFINPerformance"
    node, upstream, flags = arb.verify_profile(args.version)
    out = args.out.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        legacy_mapping, legacy_metadata = legacy_upload.prepare(node, stage)
        inputs, paths = arb.artifacts(args.manifest.resolve(), stage, ("fin", "swap"))
        # A shared Swap manifest can also pin a Vault which this suite does not use.
        artifacts = {k: {name: inputs[k][name] for name in ("source", "fin", "swap")}
                     for k in ("baseline", "candidate")}
        meta = {"started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "artifacts": artifacts, "repetitions": 2, "samples_per_run": 10,
                "simulator": arb.output("git", "rev-parse", "HEAD"),
                "node_commit": upstream["thornode"]["commit"], "node_version": args.version,
                "wasmd": upstream["wasmd"]["version"], "wasmvm": upstream["runtime"]["wasmvm"],
                "go": arb.output("go", "version", cwd=node), "ldflags": flags,
                "fixture_sha256": arb.sha(FIXTURE), "runner_sha256": arb.sha(Path(__file__)),
                "helpers_sha256": arb.sha(Path(arb.__file__)), **legacy_metadata}
        meta["suite"] = args.suite
        if operations:
            meta["operations_fixture_sha256"] = arb.sha(OPS_FIXTURE)
        if sustained:
            meta["sustained_fixture_sha256"] = arb.sha(SUSTAINED_FIXTURE)
        if context := os.environ.get("RUJIRA_SIM_COMPOSED_CONTEXT"):
            meta["configured_profile"] = {k: v for k, v in json.loads(Path(context).read_text()).items()
                                          if k != "node"}
        out.mkdir(parents=True, exist_ok=False)
        arb.save(out / "metadata.json", meta)
        overlay = stage / "overlay.json"
        replacements = {str(node / "app/rujira_fin_gas_test.go"): str(FIXTURE)}
        if operations:
            replacements[str(node / "app/rujira_fin_ops_test.go")] = str(OPS_FIXTURE)
        if sustained:
            replacements[str(node / "app/rujira_fin_sustained_test.go")] = str(SUSTAINED_FIXTURE)
        replacements.update(legacy_mapping)
        arb.save(overlay, {"Replace": replacements})
        binary = stage / "fin.test"
        subprocess.run(["go", "test", "-mod=readonly", "-tags", "mainnet", "-c",
                        "-vet=off", "-ldflags", "-s -w " + flags,
                        "-overlay", str(overlay), "-o", str(binary), "./app"], cwd=node, check=True)
        a = measure(binary, node, paths["baseline"], out / "baseline", test, cases)
        b = measure(binary, node, paths["candidate"], out / "candidate", test, cases)
    compare(a, b, meta, out, cases)


if __name__ == "__main__":
    main()
