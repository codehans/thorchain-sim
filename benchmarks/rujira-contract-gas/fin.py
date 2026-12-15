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

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fin_gas_test.go"
CASES = ([f"ccl-{n}" for n in (2, 10, 50, 100, 200)]
         + ["arb-idle", "arb-cross", "book-20", "book-100", "book-255"]
         + [f"small-{n}" for n in (1, 32, 128, 255)] + ["maker-false", "maker-true"])


def label(case):
    kind, size = case.split("-")
    if kind == "arb":
        return "Internal arbitrage, " + ("crossed" if size == "cross" else "idle")
    if kind == "maker":
        return "Swap maker " + ("enabled" if size == "true" else "disabled")
    if kind == "ccl":
        return f"{size} overlapping CCL positions"
    return ("Book query" if kind == "book" else "Small swap") + f", {size} per side"


def parse(log):
    rows = {}
    for line in log.splitlines():
        if "FIN_GAS " not in line:
            continue
        row = json.loads(line.split("FIN_GAS ", 1)[1])
        case = row.pop("case")
        if case in rows or case not in CASES:
            raise ValueError(f"{case}: duplicate or unknown result")
        if not 0 < row["gas"] <= row["limit"] or len(row["times_ns"]) != 10 or min(row["times_ns"]) <= 0:
            raise ValueError(f"{case}: invalid gas or incomplete timings")
        kind, size = case.split("-")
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
        rows[case] = row
    if set(rows) != set(CASES):
        raise ValueError(f"incomplete FIN workload: {sorted(set(CASES) - set(rows))}")
    # Identical fixed order at the touch. No deeper order or maker should fill.
    reference = rows["small-1"]["outcome"]
    for case in CASES:
        if case.startswith(("small-", "maker-")):
            out = rows[case]["outcome"]
            if (out["spent"] <= 0 or out["received"] <= 0 or out["trades"] != 1
                    or (out["maker_queries"] > 0) != (case == "maker-true")
                    or any(out[k] != reference[k] for k in ("spent", "received", "trades", "fee_balance"))):
                raise ValueError(f"{case}: fixed-order control mismatch")
    return rows


def combine(first, second):
    results = {}
    for case in CASES:
        a, b = first[case], second[case]
        if any(a[k] != b[k] for k in ("gas", "limit", "outcome")):
            raise ValueError(f"{case}: repeated gas or outcome changed")
        times = sorted(a["times_ns"] + b["times_ns"])
        results[case] = {"gas": a["gas"], "limit": a["limit"], "outcome": a["outcome"],
                         "median_ms": statistics.median(times) / 1e6,
                         "p95_ms": times[math.ceil(0.95 * len(times)) - 1] / 1e6}
    return results


def measure(binary, node, inputs, dest):
    dest.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("RUJ_PERF_")}
    env.update({f"RUJ_PERF_{name.upper()}_WASM": path for name, path in inputs.items()})
    runs = []
    for attempt in (1, 2):
        path = dest / f"run-{attempt}.log"
        with path.open("w") as stream:
            result = subprocess.run([str(binary), "-test.v", "-test.run=^TestRujiraFINPerformance$"],
                                    env=env, cwd=node / "app", stdout=stream, stderr=subprocess.STDOUT)
        log = path.read_text()
        if result.returncode or "--- PASS: TestRujiraFINPerformance " not in log or "--- SKIP:" in log:
            raise SystemExit(f"Failed or skipped FIN benchmark. See {path}")
        runs.append(parse(log))
    results = combine(*runs)
    arb.save(dest / "results.json", results)
    print(f"{dest.name}: {len(results)} FIN cases matched twice.", flush=True)
    return results


def compare(baseline, candidate, meta, dest):
    report = {}
    lines = [f"# FIN performance on THORNode {meta['node_version']}", "",
             f"**Deployed** · {meta['artifacts']['baseline']['source']}", "",
             f"**Candidate** · {meta['artifacts']['candidate']['source']}", "",
             "SDK gas and local warm timings (20 samples per build). Each row is a single "
             "operation, including internal reads. Book timings exclude API and network overhead. "
             "See [build pins](metadata.json) and [recorded outcomes](comparison.json).", "",
             "| Case | Deployed gas | Candidate gas | Change | Deployed median / p95 (ms) | "
             "Candidate median / p95 (ms) | Outcome |", "| --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for case in CASES:
        a, b = baseline[case], candidate[case]
        same = a["outcome"] == b["outcome"]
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
    parser.add_argument("manifest", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    node, upstream, flags = arb.verify_profile(args.version)
    out = args.out.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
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
                "helpers_sha256": arb.sha(Path(arb.__file__))}
        if context := os.environ.get("RUJIRA_SIM_COMPOSED_CONTEXT"):
            meta["configured_profile"] = {k: v for k, v in json.loads(Path(context).read_text()).items()
                                          if k != "node"}
        out.mkdir(parents=True, exist_ok=False)
        arb.save(out / "metadata.json", meta)
        overlay = stage / "overlay.json"
        arb.save(overlay, {"Replace": {str(node / "app/rujira_fin_gas_test.go"): str(FIXTURE)}})
        binary = stage / "fin.test"
        subprocess.run(["go", "test", "-mod=readonly", "-tags", "mainnet", "-c",
                        "-vet=off", "-ldflags", "-s -w " + flags,
                        "-overlay", str(overlay), "-o", str(binary), "./app"], cwd=node, check=True)
        a = measure(binary, node, paths["baseline"], out / "baseline")
        b = measure(binary, node, paths["candidate"], out / "candidate")
    compare(a, b, meta, out)


if __name__ == "__main__":
    main()
