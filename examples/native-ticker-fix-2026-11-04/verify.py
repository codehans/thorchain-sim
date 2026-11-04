#!/usr/bin/env python3
"""Verify recorded native-ticker compatibility, financial parity and gas limits."""
import argparse
import collections
import gzip
import hashlib
import importlib.util
import json
import lzma
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("gas_verify", ROOT.parent / "gas-benchmark-28528658/verify.py")
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts", type=Path)
    args = parser.parse_args()
    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        data = (ROOT / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest, name
        helper.privacy(data)
    report = json.loads((ROOT / "results.json").read_text())
    wasm = gzip.decompress((ROOT / "rujira_thorchain_arb.wasm.gz").read_bytes())
    assert hashlib.sha256(wasm).hexdigest() == report["wasm_sha256"]
    if args.contracts:
        for line in (ROOT / "CONTRACT_SOURCES.sha256").read_text().splitlines():
            digest, name = line.split("  ", 1)
            assert hashlib.sha256((args.contracts / name).read_bytes()).hexdigest() == digest, name
        assert (args.contracts / "artifacts/arb/rujira_thorchain_arb.wasm").read_bytes() == wasm
    parents = json.loads(lzma.decompress((ROOT / "parents.json.xz").read_bytes()))
    old = {}
    with lzma.open(ROOT.parent / "gas-benchmark-28528658/replays.jsonl.xz", "rt") as stream:
        for line in stream:
            case = json.loads(line)
            row = case["summary"]
            old[(row["height"], row["objective"], row["repeat"])] = helper.financial(case)
    repeats = collections.defaultdict(list)
    seen, compared, maximum = 0, 0, 0
    with lzma.open(ROOT / "replays.jsonl.xz", "rt") as stream:
        for line in stream:
            case = json.loads(line)
            row = case["summary"]
            assert row["wasm_sha256"] == report["wasm_sha256"]
            assert case["parent_before"] == parents[str(row["height"])]
            assert not row["errors"] and row["remaining_native_hedges"] == row["remaining_ledger_hedges"] == 0
            assert all(0 < gas < 2_000_000 for gas in row["job_gas"])
            maximum = max(maximum, *row["job_gas"])
            for step in case["request"]["steps"]:
                assert set(step) <= {"execution_height", "gas_limit", "block_time", "overrides", "executions", "balances", "after_queries"}
                assert step["overrides"] == [report["arb"] + ":@ARB_WASM@"]
            key = (row["height"], row["objective"], row["repeat"])
            if row["height"] < 28528000:
                assert helper.financial(case) == old[key]
                compared += 1
            if row["height"] == 28529466:
                first = case["result"]["steps"][0]
                calls = [c["msg"]["arb_quotes"] for c in first["wasm_calls"] if c["kind"] == "query" and "arb_quotes" in c["msg"]]
                assert [len(c["probes"]) for c in calls] == [6, 6]
                assert row["classification"] == "no_certified_profitable_lot"
            repeats[(row["height"], row["objective"])].append(helper.stable(case["result"]))
            seen += 1
    assert seen == 264 and compared == 256 and len(parents) == 66
    assert all(len(values) == 2 and values[0] == values[1] for values in repeats.values())
    assert maximum == report["max_scheduled_job_gas"]
    native = [json.loads(line) for line in gzip.decompress((ROOT / "native-app-tests.jsonl.gz").read_bytes()).splitlines()]
    assert not [r for r in native if r["Action"] in {"fail", "skip"}]
    assert len([r for r in native if r["Action"] == "pass" and "Test" in r]) == 59
    log = gzip.decompress((ROOT / "native-ticker-parity.log.gz").read_bytes()).decode()
    assert "OK: 1 passed" in log
    assert log.count("priority=39994") == 1 and log.count("priority=198") == 3
    print(f"264 deterministic replays; 256 historical financial outcomes unchanged; peak {maximum:,}/2,000,000 gas; native ticker parity and encoded privacy verified.")


if __name__ == "__main__":
    main()
