#!/usr/bin/env python3
"""Compare bRUNE maker, native refund and revenue gas on one configured node."""

import argparse
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import arb

HERE = Path(__file__).resolve().parent
SUITE = HERE / "brune_gas_test.go"
CASES = (
    "buy-1-node", "buy-69-nodes", "buy-32-swaps-69-nodes",
    "sell-1-tier", "sell-many-tiers", "sell-69-nodes",
    "sell-active-node-only", "sell-while-churning", "sell-after-bond-return",
    "sell-after-native-leave-refund", "maker-not-selected",
    "maker-not-selected-32-same-block", "maker-not-selected-32-next-blocks",
    "maker-disabled-32-same-block", "maker-not-selected-32-one-node",
    "refresh-cold-69-nodes", "refresh-warm-69-nodes", "churn-state-refresh",
    "revenue-after-quiet-period",
)


def parse(log):
    gas, outcomes, native = {}, {}, {}
    for line in log.splitlines():
        if "BRUNE_GAS case=" in line:
            fields = dict(re.findall(r"(\w+)=([^\s]+)", line.split("BRUNE_GAS ", 1)[1]))
            case = fields["case"]
            if case in gas:
                raise ValueError(f"duplicate gas row: {case}")
            gas[case] = {k: int(v) for k, v in fields.items()
                         if k in {"gas", "max_gas", "transactions", "recognition_gas", "payment_gas"}}
            gas[case].setdefault("max_gas", gas[case]["gas"])
        if "BRUNE_OUTCOME case=" in line:
            match = re.search(r"BRUNE_OUTCOME case=([^ ]+) json=(\{.*\})", line)
            if not match or match[1] in outcomes:
                raise ValueError("invalid or duplicate outcome row")
            outcomes[match[1]] = json.loads(match[2])
        if "BRUNE_NATIVE case=" in line:
            fields = dict(re.findall(r"(\w+)=([^\s]+)", line.split("BRUNE_NATIVE ", 1)[1]))
            native[fields["case"]] = {k: int(v) for k, v in fields.items() if k != "case"}
    if list(gas) != list(CASES) or set(outcomes) != set(CASES):
        raise ValueError("incomplete or reordered bRUNE workload")
    for case in CASES:
        if gas[case]["gas"] <= 0 or gas[case]["max_gas"] <= 0:
            raise ValueError(f"{case}: missing gas")
        if gas[case]["max_gas"] > gas[case]["gas"]:
            raise ValueError(f"{case}: peak exceeds total")
    if list(native) != ["sell-after-native-leave-refund"] or any(
        value <= 0 for value in native["sell-after-native-leave-refund"].values()
    ):
        raise ValueError("native refund was not measured")
    return {case: {"gas": gas[case], "outcome": outcomes[case],
                   **({"native": native[case]} if case in native else {})} for case in CASES}


def measure(binary, node, inputs, out):
    env = dict(os.environ, RUJ_BRUNE_WASM=inputs["brune"], RUJ_BRUNE_FIN_WASM=inputs["fin"])
    out.mkdir()
    reference = None
    for attempt in (1, 2):
        log = out / f"run-{attempt}.log"
        with log.open("w") as stream:
            result = subprocess.run([str(binary), "-test.v", "-test.run=^TestBruneGas$"],
                                    cwd=node / "app", env=env, stdout=stream, stderr=subprocess.STDOUT)
        if result.returncode:
            raise SystemExit(f"{out.name} run {attempt} failed. See {log}")
        rows = parse(log.read_text())
        if reference is not None and reference != rows:
            raise SystemExit(f"{out.name} gas or outcomes changed between repetitions. See {out}")
        reference = rows
    arb.save(out / "results.json", reference)
    print(f"{out.name}: {len(CASES)} cases matched twice.", flush=True)
    return reference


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
        manifest, inputs = arb.artifacts(args.manifest.resolve(), stage, ("brune", "fin"))
        metadata = {
            "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "artifacts": manifest, "simulator": arb.output("git", "rev-parse", "HEAD"),
            "node_commit": upstream["thornode"]["commit"], "node_version": args.version,
            "wasmd": upstream["wasmd"]["version"], "wasmvm": upstream["runtime"]["wasmvm"],
            "go": arb.output("go", "version", cwd=node), "fixture_sha256": arb.sha(SUITE),
            "runner_sha256": arb.sha(Path(__file__)), "ldflags": flags, "repetitions": 2,
        }
        context_path = os.environ.get("RUJIRA_SIM_COMPOSED_CONTEXT")
        if context_path:
            metadata["configured_profile"] = {
                key: value for key, value in json.loads(Path(context_path).read_text()).items()
                if key != "node"
            }
        out.mkdir(parents=True, exist_ok=False)
        arb.save(out / "metadata.json", metadata)
        overlay = stage / "overlay.json"
        arb.save(overlay, {"Replace": {str(node / "app/rujira_brune_gas_test.go"): str(SUITE)}})
        binary = stage / "brune.test"
        subprocess.run(["go", "test", "-mod=readonly", "-tags", "mainnet", "-c",
                        "-vet=off", "-ldflags", "-s -w " + flags,
                        "-overlay", str(overlay), "-o", str(binary), "./app"], cwd=node, check=True)
        baseline = measure(binary, node, inputs["baseline"], out / "baseline")
        candidate = measure(binary, node, inputs["candidate"], out / "candidate")
    report = {}
    for case in CASES:
        left, right = baseline[case], candidate[case]
        a, b = left["gas"]["gas"], right["gas"]["gas"]
        report[case] = {"baseline_gas": a, "candidate_gas": b,
                        "change_pct": round(100 * (b / a - 1), 3),
                        "changed_outcome": left["outcome"] != right["outcome"],
                        "baseline_native": left.get("native"), "candidate_native": right.get("native")}
    arb.save(out / "comparison.json", report)
    print(f"Results in {out}")
    if any(row["changed_outcome"] for row in report.values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
