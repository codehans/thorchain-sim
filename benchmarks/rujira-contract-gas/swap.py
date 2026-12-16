#!/usr/bin/env python3
"""Compare FIN/Swap on one pinned simulator with matched Wasm and native runtime checks."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import arb
import legacy_upload

HERE = Path(__file__).resolve().parent
SUITE = HERE / "swap_gas_test.go"
# Historical mixed-liquidity inputs, plus the two missing reverse queue loads.
# Direction, input in atoms, extra orders, initial queue (None skips native settlement).
MIXED = {
    "normal": ("forward", 20_000_000_000, 0, None),
    "stress32": ("forward", 40_000_000_000, 32, None),
    "stress128": ("forward", 40_000_000_000, 128, None),
    "reverse": ("reverse", 8_000_000_000, 0, None),
    "reverse32": ("reverse", 8_000_000_000, 32, None),
    "reverse128": ("reverse", 8_000_000_000, 128, None),
    "swap-queue0": ("forward", 40_000_000_000, 0, 0),
    "swap-queue9": ("forward", 40_000_000_000, 0, 9),
    "swap-queue49": ("forward", 40_000_000_000, 0, 49),
    "swap-reverse": ("reverse", 8_000_000_000, 0, 0),
    "swap-reverse9": ("reverse", 8_000_000_000, 0, 9),
    "swap-reverse49": ("reverse", 8_000_000_000, 0, 49),
}
QUOTE = [f"{side}-{key}" for side in ("buy", "sell")
         for key in ("quote-1", "quote-32", "quote-63", "next")]
BOOK = ["book-20", "book-255"]
TRADES = ["buy", "sell", "two-pool", "depth-32", "depth-63", "burst-8",
          "vault-buy", "vault-sell", "vault-30"]
CASES = list(MIXED) + QUOTE + BOOK + TRADES
METRICS = {"gas", "control", "maker_gas", "quote_gas", "fin_gas", "repay_gas", "repay_control"}


def parse_mixed(case, log):
    """Distinguish FIN execution alone from the full transaction plus native EndBlock."""
    def value(key):
        lines = [line.split(key, 1)[1] for line in log.splitlines() if key in line]
        if len(lines) != 1:
            raise ValueError(f"{case}: expected one {key} row")
        return lines[0]

    def fields(prefix):
        label = prefix.split()[-1]
        return dict(x.split("=", 1) for x in (label + value(prefix)).split())

    direction, amount, extra, queue = MIXED[case]
    fin = fields("MIXED_FIN direction=")
    output = json.loads(value("MIXED_FIN_OUTCOME json="))
    if (fin["direction"] != direction or int(fin["input"]) != amount
            or int(fin["extra_orders"]) != extra or int(fin["queue_entries"]) != (queue or 0)
            or len(output["extra_order_filled"]) != extra
            or len(output["trade_sources"]) != int(fin["trades"])
            or set(output["trade_sources"]) != {"fixed", "oracle", "ccl", "maker"}
            or fin["received"] != output["trader_received"] or fin["spent"] != output["trader_spent"]
            or not 0 < int(fin["spent"]) <= amount or int(fin["received"]) <= 0):
        raise ValueError(f"{case}: wrong mix or trader amounts")
    row = {"gas": int(fin["gas"]), "quote_gas": int(value("MIXED_FIN quote_gas=")), "fin": output}
    if queue is not None:
        stats = fields("MIXED_SWAP queue_entries=")
        paid = json.loads(value("MIXED_SWAP_OUTCOME json="))
        if (int(stats["queue_entries"]) != queue or int(stats["queue_before"]) != queue
                or int(stats["maker_remaining"]) != 0 or paid["maker_remaining"] != 0
                or int(stats["maker_swap_events"]) < 1 or paid["native_maker_swaps"] < 1
                or int(stats["native_maker_swaps"]) != paid["native_maker_swaps"]
                or not 0 <= paid["queue_after"] <= queue or int(stats["queue_after"]) != paid["queue_after"]
                or paid["balances"]["trader"] != output["balances"]["trader"]):
            raise ValueError(f"{case}: unexpected queue or settlement")
        row.update(fin_gas=row["gas"], gas=int(stats["lifecycle_gas"]),
                   maker_gas=int(stats["maker_execute_gas"]), settlement=paid)
    if any(row[k] <= 0 for k in METRICS & row.keys()):
        raise ValueError(f"{case}: missing gas")
    return row


def parse_swap(log):
    rows = {}
    for line in log.splitlines():
        if "SWAP_GAS " not in line:
            continue
        row = json.loads(line.split("SWAP_GAS ", 1)[1])
        case = row.pop("case")
        if case in rows:
            raise ValueError(f"{case}: duplicate result")
        rows[case] = row
        if case == "book-255" and row == {"status": "tier-bound"}:
            continue
        if row.get("gas", 0) <= 0:
            raise ValueError(f"{case}: missing gas")
        if case in TRADES:
            trades = 8 if case == "burst-8" else 1
            if (row["trades"] != trades or len(row["lots"]) != trades or row["hedges"] < trades
                    or not 0 < row["maker_gas"] <= row["gas"] or not 0 < row["control"] < row["gas"]):
                raise ValueError(f"{case}: incomplete fills or gas")
            if case.startswith("vault-") and (row["borrows"] != 1 or row["debt_before"] <= 0
                    or row["debt_after"] != "0" or not 0 < row["repay_control"] < row["repay_gas"]):
                raise ValueError(f"{case}: expected a loan followed by repayment")
    if set(rows) != set(QUOTE + BOOK + TRADES):
        raise ValueError("unexpected or incomplete Swap workload")
    return rows


def compare(before, after):
    if set(before) != set(CASES) or set(after) != set(CASES):
        raise ValueError("incomplete comparison")
    result = {}
    for case in CASES:
        left, right = before[case], after[case]
        changes = sorted(k for k in (left.keys() | right.keys()) - METRICS if left.get(k) != right.get(k))
        for key in ("control", "repay_control"):
            if left.get(key) != right.get(key):
                changes.append(key)
        measures = {}
        for key in sorted((left.keys() | right.keys()) & METRICS):
            a, b = left.get(key), right.get(key)
            measures[key] = {"baseline": a, "candidate": b,
                             "change_pct": round((b - a) * 100 / a, 3) if a and b else None}
        result[case] = {"metrics": measures, "changes": changes}
    return result


def render(report, meta, before, after):
    title = "Diagnostic only" if meta["diagnostic"] else "Local comparison"
    lines = [f"# {title} on THORNode {meta['node_version']}", "",
             f"Measured {meta['started_utc'][:10]} UTC on synthetic state. "
             f"Baseline {meta['artifacts']['baseline']['source']}. "
             f"Candidate {meta['artifacts']['candidate']['source']}.", "",
             "SDK gas. FIN-only rows exclude EndBlock. Lifecycle rows include the native queue. "
             "Quote and book reads are separate. A dash means no comparable successful measurement.", ""]
    for label, names in [
        ("Mixed FIN swaps", list(MIXED)[:6]), ("Mixed swaps through EndBlock", list(MIXED)[6:]),
        ("Maker quotes and FIN book reads", QUOTE + BOOK), ("Maker-only swaps through EndBlock", TRADES),
        ("Following block repayment", [name for name in TRADES if name.startswith("vault-")]),
    ]:
        key = "repay_gas" if label.startswith("Following") else "gas"
        lines.extend([f"## {label}", "", "| Case | Baseline | Candidate | Change | Outcome |",
                      "| --- | ---: | ---: | ---: | --- |"])
        for case in names:
            diff = report[case]
            amounts = diff["metrics"].get(key, {})
            a, b = amounts.get("baseline"), amounts.get("candidate")
            change = amounts.get("change_pct")
            outcome = ", ".join(diff["changes"]) or "Same"
            if case.endswith("-next"):
                outcome = " → ".join("Quote" if row[case]["quoted"] else "End" for row in (before, after))
            if case == "book-255":
                outcome = " → ".join(row[case]["status"] for row in (before, after))
            delta = f"{change:+.3f}%" if change is not None and not diff["changes"] else "—"
            cells = [f"{v:,}" if v else "—" for v in (a, b)]
            lines.append(f"| {case} | {cells[0]} | {cells[1]} | {delta} | {outcome} |")
        lines.append("")
    return "\n".join(lines)


def overlay(stage, node, version):
    # The existing mixed test may pin a synthetic validator to an old version.
    # Align only that test constant in a temporary overlay. Never alter node logic.
    mixed = node / "app/simulation_mixed_liquidity_test.go"
    replacement = {str(node / "app/rujira_swap_gas_test.go"): str(SUITE)}
    fixture = mixed if mixed.is_file() else HERE / "mixed_fin_gas_test.go"
    source = fixture.read_text()
    text, count = re.subn(r'(?m)^(\s*node\.Version\s*=\s*)"\d+\.\d+\.\d+"$',
                          lambda m: m[1] + json.dumps(version), source)
    if count > 1:
        raise ValueError("unexpected mixed fixture version assignments")
    effective = fixture
    if text != source or fixture != mixed:
        effective = stage / mixed.name
        effective.write_text(text)
        replacement[str(mixed)] = str(effective)
    legacy_mapping, legacy_metadata = legacy_upload.prepare(node, stage)
    replacement.update(legacy_mapping)
    arb.save(stage / "overlay.json", {"Replace": replacement})
    return {"mixed_original": arb.sha(fixture), "mixed_effective": arb.sha(effective),
            "validator_override": text != source, **legacy_metadata}


def measure(binary, node, paths, dest, mixed_only=False):
    base = {k: v for k, v in os.environ.items() if not k.startswith("RUJ_PERF_")}
    base.update({f"RUJ_PERF_{name.upper()}_WASM": path for name, path in paths.items()})
    dest.mkdir()
    reference = None
    for attempt in (1, 2):
        folder = dest / f"run-{attempt}"
        folder.mkdir()

        def run(test, name, **options):
            log = folder / f"{name}.log"
            with log.open("w") as stream:
                result = subprocess.run([str(binary), "-test.v", f"-test.run=^{test}$"],
                                        env=dict(base, **options), cwd=node / "app",
                                        stdout=stream, stderr=subprocess.STDOUT)
            text = log.read_text()
            if result.returncode or f"--- PASS: {test} " not in text or "--- SKIP:" in text:
                raise SystemExit(f"Benchmark failed or skipped. See {log}")
            return text

        rows = {} if mixed_only else parse_swap(run("TestRujiraSwapGas", "maker"))
        for case, (direction, amount, extra, queue) in MIXED.items():
            raw = run("TestMixedFINLiquidityGas", case, RUJ_PERF_DIRECTION=direction,
                      RUJ_PERF_INPUT=str(amount), RUJ_PERF_EXTRA_ORDERS=str(extra),
                      RUJ_PERF_LIFECYCLE=str(int(queue is not None)), RUJ_PERF_QUEUE_ENTRIES=str(queue or 0))
            rows[case] = parse_mixed(case, raw)
        if reference is not None and reference != rows:
            changed = [case for case in rows if reference[case] != rows[case]]
            raise SystemExit(f"{dest.name} repetitions differ for {changed}. See {dest}")
        reference = rows
    arb.save(dest / "results.json", reference)
    print(f"{dest.name}: {len(rows)} rows matched twice.", flush=True)
    return reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="exact THORNode release")
    parser.add_argument("--diagnostic", action="store_true", help="label a rehearsal")
    parser.add_argument("--suite", choices=("all", "mixed"), default="all",
                        help="use mixed FIN swaps alone for historical maker compatibility")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    node, upstream, flags = arb.verify_profile(args.version)
    out = args.out.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        inputs, paths = arb.artifacts(args.manifest.resolve(), stage, ("fin", "swap", "vault"))
        if inputs["baseline"]["vault"] != inputs["candidate"]["vault"]:
            raise ValueError("use identical supporting Vault Wasm")
        meta = {
            "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "diagnostic": args.diagnostic, "artifacts": inputs, "repetitions": 2,
            "simulator": arb.output("git", "rev-parse", "HEAD"),
            "node_commit": upstream["thornode"]["commit"], "node_version": args.version,
            "wasmd": upstream["wasmd"]["version"], "wasmvm": upstream["runtime"]["wasmvm"],
            "go": arb.output("go", "version", cwd=node), "ldflags": flags, "mixed_cases": MIXED,
            "fixture_sha256": arb.sha(SUITE), "runner_sha256": arb.sha(Path(__file__)),
            "suite": args.suite,
            "helpers_sha256": arb.sha(Path(arb.__file__)), **overlay(stage, node, args.version),
        }
        context_path = os.environ.get("RUJIRA_SIM_COMPOSED_CONTEXT")
        if context_path:
            meta["configured_profile"] = {
                key: value for key, value in json.loads(Path(context_path).read_text()).items()
                if key != "node"
            }
        out.mkdir(parents=True, exist_ok=False)
        arb.save(out / "metadata.json", meta)
        binary = stage / "swap.test"
        subprocess.run(["go", "test", "-mod=readonly", "-tags", "mainnet", "-c",
                        "-vet=off", "-ldflags", "-s -w " + flags,
                        "-overlay", str(stage / "overlay.json"), "-o", str(binary), "./app"],
                       cwd=node, check=True)
        baseline = measure(binary, node, paths["baseline"], out / "baseline", args.suite == "mixed")
        candidate = measure(binary, node, paths["candidate"], out / "candidate", args.suite == "mixed")
    if args.suite == "mixed":
        report = compare({**{case: {} for case in QUOTE + BOOK + TRADES}, **baseline},
                         {**{case: {} for case in QUOTE + BOOK + TRADES}, **candidate})
        report = {case: report[case] for case in MIXED}
    else:
        report = compare(baseline, candidate)
    arb.save(out / "comparison.json", report)
    if args.suite == "mixed":
        # Render the two relevant groups without pretending maker-only cases ran.
        lines = [f"# Mixed FIN swaps on THORNode {args.version}", "",
                 "SDK gas. FIN-only rows exclude EndBlock; lifecycle rows include it.", "",
                 "| Case | Previous gas | Deployed gas | Change | Outcome |",
                 "| --- | ---: | ---: | ---: | --- |"]
        for case in MIXED:
            item = report[case]
            m = item["metrics"]["gas"]
            change = m["change_pct"]
            outcome = ", ".join(item["changes"]) or "Same"
            lines.append(f"| {case} | {m['baseline']:,} | {m['candidate']:,} | "
                         f"{change:+.3f}% | {outcome} |")
        lines.append("")
        (out / "comparison.md").write_text("\n".join(lines))
    else:
        (out / "comparison.md").write_text(render(report, meta, baseline, candidate))
    changes = {case: item["changes"] for case, item in report.items() if item["changes"]}
    print(f"Results in {out}")
    if changes:
        print(f"Review outcome changes: {changes}")
        raise SystemExit(2)


if __name__ == "__main__":
    main()
