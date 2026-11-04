#!/usr/bin/env python3
"""Verify the recorded public-FIN replay, bytecode, limits and path privacy."""
import argparse
import base64
from collections import Counter, defaultdict
from decimal import Decimal
import gzip
import hashlib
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
        return {key: stable(item) for key, item in value.items()
                if key not in {"diagnostics", "prepare_nanos", "execution_nanos"}}
    return value


def privacy(data, depth=0):
    assert not PRIVATE_PATH.search(data), "local user path"
    if depth >= 8:
        return
    if data.startswith(b"\x1f\x8b"):
        return privacy(gzip.decompress(data), depth + 1)
    try:
        value = json.loads(data)
    except (ValueError, UnicodeError):
        return

    def visit(item):
        if isinstance(item, dict):
            for key, value in item.items():
                visit(key)
                visit(value)
        elif isinstance(item, list):
            for value in item:
                visit(value)
        elif isinstance(item, str):
            assert not PRIVATE_PATH.search(item.encode())
            if len(item) >= 24 and len(item) % 4 == 0:
                try:
                    decoded = base64.b64decode(item, validate=True)
                except ValueError:
                    return
                privacy(decoded, depth + 1)
    visit(value)


def attributes(event):
    return {a["key"]: a["value"] for a in event.get("attributes", [])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts", type=Path, help="also verify the current contract source manifest")
    args = parser.parse_args()
    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    findings = json.loads((ROOT / "results.json").read_text())
    summary = json.loads((ROOT / "summary.json").read_text())
    expected_hash = findings["build"]["wasm_sha256"]
    wasm = gzip.decompress((ROOT / "rujira_thorchain_arb.wasm.gz").read_bytes())
    assert hashlib.sha256(wasm).hexdigest() == expected_hash
    assert wasm.startswith(b"\0asm")
    if args.contracts:
        for line in (ROOT / "CONTRACT_SOURCES.sha256").read_text().splitlines():
            digest, name = line.split("  ", 1)
            assert hashlib.sha256((args.contracts / name).read_bytes()).hexdigest() == digest, name
        artifact = args.contracts / "artifacts/arb/rujira_thorchain_arb.wasm"
        if artifact.exists():
            assert artifact.read_bytes() == wasm
    actor, fin = findings["contracts"]["arb"], findings["contracts"]["fin"]
    parents = json.loads(gzip.decompress((ROOT / "parent-after.json.gz").read_bytes()))
    repeats, objectives = defaultdict(list), defaultdict(list)
    classifications, seen = Counter(), []
    maximum = 0
    with lzma.open(ROOT / "replays.jsonl.xz", "rb") as stream:
        for line in stream:
            privacy(line)
            case = json.loads(line)
            row, request, result = case["summary"], case["request"], case["result"]
            height = row["height"]
            assert case["parent_before"] == parents[str(height)]
            assert len(case["parent_before"]) == 7
            for observation in case["parent_before"].values():
                assert hashlib.sha256(base64.b64decode(observation["response"])).hexdigest() == observation["sha256"]
            assert result["snapshot_height"] == height
            assert len(request["steps"]) == len(result["steps"]) == 2
            assert row["wasm_sha256"] == expected_hash
            first, second = result["steps"]
            assert first["queue_after"] == second["queue_before"]
            assert [s["execution_height"] for s in result["steps"]] == [height + 1, height + 2]
            assert len(first["scheduled"]) == 5 and not second.get("scheduled")
            for index, (req, step) in enumerate(zip(request["steps"], result["steps"])):
                assert set(req) <= {"execution_height", "gas_limit", "block_time", "overrides", "executions", "balances", "after_queries"}
                assert req["overrides"] == [actor + ":@ARB_WASM@"]
                assert len(step["overrides"]) == 1
                assert step["overrides"][0]["address"] == actor
                assert step["overrides"][0]["checksum"] == expected_hash
                assert req["block_time"] == step["block_time"]
                assert len(req["executions"]) == 1
                call = req["executions"][0]
                assert call["contract"] == (fin if index == 0 else actor)
                assert call["msg"] == ({"arb": {"objective": row["objective"]}} if index == 0 else {"assert_hedges": {}})
                assert not any(j.get("error") for j in step.get("scheduled", []))
            for job in first["scheduled"]:
                assert 0 < job["gas_used"] < findings["job_gas_limit"]
                maximum = max(maximum, job["gas_used"])
            assert row["job_gas"] == [j["gas_used"] for j in first["scheduled"]]
            assert row["remaining_native_hedges"] == row["remaining_ledger_hedges"] == 0
            assert second["query_results"][0]["pending_hedges"] == 0
            owned = [q for q in first["queue_after"] if q.get("tx", {}).get("from_address") == actor]
            assert not owned
            if row["classification"] == "settled_arbitrage":
                assert row["lots"] and row["native_receipts"]
                assert all(value >= 0 for value in row["actor_delta"].values())
                assert any(value > 0 for value in row["actor_delta"].values())
                assert all(Decimal(lot["fin_surplus_value"]) > 0 for lot in row["lots"])
                for txid in row["native_receipts"]:
                    legs = [attributes(e) for e in first["events"] if e["type"] == "swap" and attributes(e).get("id") == txid]
                    assert len(legs) == 2 and all(leg["from"] == actor for leg in legs)
                    assert all(int(leg["swap_slip"]) >= 10 for leg in legs)
            else:
                assert row["classification"] == "no_certified_profitable_lot"
                assert not row["native_receipts"] and not row["lots"]
                assert not any(row["actor_delta"].values())
            repeats[(height, row["objective"])].append(stable(result))
            objectives[height].append(row["classification"])
            classifications[row["classification"]] += 1
            seen.append(row)
    assert sorted(seen, key=lambda r: (r["height"], r["objective"], r["repeat"])) == sorted(summary, key=lambda r: (r["height"], r["objective"], r["repeat"]))
    assert len(seen) == 256 and len(objectives) == 64
    assert all(len(values) == 2 and values[0] == values[1] for values in repeats.values())
    assert classifications == {"settled_arbitrage": 32, "no_certified_profitable_lot": 224}
    assert all(len(values) == 4 and len(set(values)) == 1 for values in objectives.values())
    assert maximum == findings["max_scheduled_job_gas"] == 1_937_218
    diagnostic = json.loads(gzip.decompress((ROOT / "quote-diagnostics.json.gz").read_bytes()))
    assert diagnostic["wasm_sha256"] == expected_hash and len(diagnostic["rows"]) == 56
    assert sum(any(row["priced_probe_counts"]) for row in diagnostic["rows"]) == 48
    for path in ROOT.iterdir():
        if path.is_file() and path.suffix != ".xz":
            privacy(path.read_bytes())
    print("256 deterministic scenarios; 8 profitable states; 0 job errors; max 1,937,218/2,000,000 gas; 64 unchanged sets of seven parent observations; bytecode, source hashes and encoded path privacy verified.")


if __name__ == "__main__":
    main()
