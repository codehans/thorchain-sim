#!/usr/bin/env python3
"""Verify recorded gas, financial parity, determinism, artifacts and path privacy."""
import argparse
import base64
from collections import Counter, defaultdict
import gzip
import hashlib
import io
import json
import lzma
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
PRIVATE_PATH = re.compile(rb"/(?:Users|home)/[^/\s\x00]+/")


def stable(value):
    if isinstance(value, list):
        return [stable(item) for item in value]
    if isinstance(value, dict):
        return {k: stable(v) for k, v in value.items()
                if k not in {"diagnostics", "prepare_nanos", "execution_nanos"}}
    return value


def privacy(data, depth=0):
    assert not PRIVATE_PATH.search(data), "local user path"
    if depth >= 10:
        return
    if data.startswith(b"\x1f\x8b"):
        return privacy(gzip.decompress(data), depth + 1)
    if data.startswith(b"\xfd7zXZ\0"):
        with lzma.open(io.BytesIO(data), "rb") as stream:
            for line in stream:
                privacy(line, depth + 1)
        return
    try:
        value = json.loads(data)
    except (ValueError, UnicodeError):
        return

    def visit(item):
        if isinstance(item, dict):
            for k, v in item.items():
                visit(k)
                visit(v)
        elif isinstance(item, list):
            for v in item:
                visit(v)
        elif isinstance(item, str):
            assert not PRIVATE_PATH.search(item.encode())
            if len(item) >= 24 and len(item) % 4 == 0:
                try:
                    decoded = base64.b64decode(item, validate=True)
                except ValueError:
                    return
                privacy(decoded, depth + 1)
    visit(value)


def rows(name):
    with lzma.open(ROOT / name, "rt") as stream:
        for line in stream:
            yield json.loads(line)


def financial(case):
    row = case["summary"]
    return {
        "summary": {k: row[k] for k in ["classification", "lots", "native_receipts",
                    "actor_delta", "remaining_native_hedges", "remaining_ledger_hedges"]},
        "states": [{k: step[k] for k in ["balances", "queue_after", "query_results"]}
                   for step in case["result"]["steps"]],
        "swaps": [[e for e in step["events"] if e["type"] == "swap"]
                  for step in case["result"]["steps"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts", type=Path)
    args = parser.parse_args()
    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    report = json.loads((ROOT / "results.json").read_text())
    actor, fin = report["contracts"]["arb"], report["contracts"]["fin"]
    expected = report["build"]["wasm_sha256"]
    wasm = gzip.decompress((ROOT / "rujira_thorchain_arb.wasm.gz").read_bytes())
    assert wasm.startswith(b"\0asm") and hashlib.sha256(wasm).hexdigest() == expected
    old = gzip.decompress((ROOT / "baseline_arb.wasm.gz").read_bytes())
    assert hashlib.sha256(old).hexdigest() == report["baseline"]["wasm_sha256"]
    if args.contracts:
        for line in (ROOT / "CONTRACT_SOURCES.sha256").read_text().splitlines():
            digest, name = line.split("  ", 1)
            assert hashlib.sha256((args.contracts / name).read_bytes()).hexdigest() == digest, name
        assert (args.contracts / "artifacts/arb/rujira_thorchain_arb.wasm").read_bytes() == wasm
    parents = json.loads(gzip.decompress((ROOT / "parent-after.json.gz").read_bytes()))
    repeats, seen = defaultdict(list), []
    maximum = 0
    pinned = []
    financials = {}
    for case in rows("replays.jsonl.xz"):
        row, request, result = case["summary"], case["request"], case["result"]
        height = row["height"]
        assert case["parent_before"] == parents[str(height)]
        assert len(case["parent_before"]) == 7
        for observation in case["parent_before"].values():
            assert hashlib.sha256(base64.b64decode(observation["response"])).hexdigest() == observation["sha256"]
        assert result["snapshot_height"] == height and row["wasm_sha256"] == expected
        assert len(request["steps"]) == len(result["steps"]) == 2
        first, second = result["steps"]
        assert first["queue_after"] == second["queue_before"]
        assert len(first["scheduled"]) == 5 and not second.get("scheduled")
        for index, (req, step) in enumerate(zip(request["steps"], result["steps"])):
            assert set(req) <= {"execution_height", "gas_limit", "block_time", "overrides", "executions", "balances", "after_queries"}
            assert req["overrides"] == [actor + ":@ARB_WASM@"]
            assert len(step["overrides"]) == 1
            assert step["overrides"][0]["address"] == actor
            assert step["overrides"][0]["checksum"] == expected
            assert step["execution_height"] == height + index + 1
            assert req["block_time"] == step["block_time"]
            assert len(req["executions"]) == 1
            call = req["executions"][0]
            assert call["contract"] == (fin if index == 0 else actor)
            assert call["msg"] == ({"arb": {"objective": row["objective"]}} if index == 0 else {"assert_hedges": {}})
            assert not any(job.get("error") for job in step.get("scheduled", []))
        assert row["job_gas"] == [job["gas_used"] for job in first["scheduled"]]
        assert all(0 < gas < 2_000_000 for gas in row["job_gas"])
        maximum = max(maximum, *row["job_gas"])
        assert row["remaining_native_hedges"] == row["remaining_ledger_hedges"] == 0
        assert second["query_results"][0]["pending_hedges"] == 0
        assert not [q for q in first["queue_after"] if q.get("tx", {}).get("from_address") == actor]
        if row["classification"] == "settled_arbitrage":
            assert row["lots"] and row["native_receipts"]
            assert all(n >= 0 for n in row["actor_delta"].values())
            assert any(n > 0 for n in row["actor_delta"].values())
            for txid in row["native_receipts"]:
                legs = [e for e in first["events"] if e["type"] == "swap"
                        and {a["key"]: a["value"] for a in e["attributes"]}.get("id") == txid]
                assert len(legs) == 2
        else:
            assert row["classification"] == "no_certified_profitable_lot"
            assert not row["native_receipts"] and not row["lots"]
            assert not any(row["actor_delta"].values())
        repeats[(height, row["objective"])].append(stable(result))
        financials[(height, row["objective"], row["repeat"])] = financial(case)
        if height == 28528658:
            quotes = [call["msg"]["arb_quotes"] for call in first["wasm_calls"]
                      if call["kind"] == "query" and "arb_quotes" in call["msg"]]
            assert [len(q["probes"]) for q in quotes] == [6, 6]
            assert not quotes[0].get("continuation") and quotes[1]["continuation"]
            pinned.append(row)
        seen.append(row)
    assert len(seen) == report["scenarios"]
    assert len(parents) == report["states"]
    assert all(len(values) == 2 and values[0] == values[1] for values in repeats.values())
    assert Counter(r["classification"] for r in seen) == report["classifications"]
    assert maximum == report["max_scheduled_job_gas"]
    assert len(pinned) == 4
    assert max(max(r["job_gas"]) for r in pinned) == report["benchmark"]["peak_gas"]
    baseline = list(rows("baseline.jsonl.xz"))
    assert len(baseline) == 4
    for case in baseline:
        row = case["summary"]
        assert row["height"] == 28528658 and row["classification"] == "job_failure"
        assert row["job_gas"][0] == 2_000_000 and row["errors"]
        assert row["wasm_sha256"] == report["baseline"]["wasm_sha256"]
        assert case["parent_before"] == parents["28528658"]
    comparison = ROOT.parent / "arb-model-replay-2026-11-04/replays.jsonl.xz"
    assert hashlib.sha256(comparison.read_bytes()).hexdigest() == report["historical_comparison"]["baseline_evidence_sha256"]
    compared = 0
    with lzma.open(comparison, "rt") as stream:
        for line in stream:
            case = json.loads(line)
            row = case["summary"]
            assert financial(case) == financials[(row["height"], row["objective"], row["repeat"])]
            compared += 1
    assert compared == 256
    native = [json.loads(line) for line in gzip.decompress((ROOT / "native-tests.jsonl.gz").read_bytes()).splitlines()]
    assert not [r for r in native if r["Action"] in {"fail", "skip"}]
    assert len([r for r in native if r["Action"] == "pass" and "Test" in r]) == 59
    names = {r["Test"] for r in native if r["Action"] == "pass" and "Test" in r}
    assert len([name for name in names if not any(n.startswith(name + "/") for n in names)]) == 53
    tests = gzip.decompress((ROOT / "workspace-tests.log.gz").read_bytes()).decode()
    totals = [tuple(map(int, match)) for match in re.findall(
        r"test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored", tests)]
    assert tuple(map(sum, zip(*totals))) == (441, 0, 3)
    clippy = gzip.decompress((ROOT / "workspace-clippy.log.gz").read_bytes()).decode()
    assert "Finished `dev` profile" in clippy and "error:" not in clippy
    for path in ROOT.iterdir():
        if path.is_file():
            privacy(path.read_bytes())
    print(f"{len(seen)} deterministic scenarios; max {maximum:,}/2,000,000 gas; 256 historical financial outcomes unchanged; parent state, build and encoded path privacy verified.")


if __name__ == "__main__":
    main()
