#!/usr/bin/env python3
"""Verify the recorded KV-loader gas, halt parity, repeats and privacy."""
import base64
from collections import Counter, defaultdict
import gzip
import hashlib
import importlib.util
import json
import lzma
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("checks", ROOT.parent / "gas-benchmark-28528658/verify.py")
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


def load(name):
    raw = (ROOT / name).read_bytes()
    return json.loads(gzip.decompress(raw) if name.endswith(".gz") else raw)


def rows(name):
    with lzma.open(ROOT / name, "rt") as f:
        yield from map(json.loads, f)


def main():
    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    report = load("results.json")
    for label, name in [("default", "default"), ("no_halt", "no-halt"), ("validated", "validated")]:
        digest = report["default_wasm_sha256"] if label == "default" else report["candidates"][label]["wasm_sha256"]
        wasm = gzip.decompress((ROOT / (name + ".wasm.gz")).read_bytes())
        assert wasm.startswith(b"\0asm") and hashlib.sha256(wasm).hexdigest() == digest
    assert report["height"] == 28529669 and len(report["core_assets"]) == 17
    assert len(report["native_pools"]) == 56 and report["native_halted_count"] == 28
    assert sum(report["native_reference"][a]["gas"] for a in report["core_assets"]) == 5_406_710
    parent = load("parents.json.gz")
    assert parent["before"] == parent["after"]
    repeats = defaultdict(list)
    profiles = {}
    for row in rows("profiles.jsonl.xz"):
        result = row["result"]
        assert result["snapshot_height"] == report["height"]
        repeats[row["name"]].append(checks.stable(result))
        profiles[row["name"]] = result
        for q in result.get("custom_queries", []):
            assert q["store"] == "thorchain" and q["gas_used"] > 0
            key = base64.b64decode(q["key"])
            assert key.startswith((b"pool//", b"mimir//", b"ragnarokHeight//"))
    assert len(repeats) * 2 == report["scenario_count"] == 146
    assert all(len(r) == 2 and r[0] == r[1] for r in repeats.values())
    for label in ["no_halt", "validated"]:
        recorded = report["candidates"][label]
        total = recorded["empty_query_gas"] + sum(r["wasm_marginal_gas"] for r in recorded["marginal"])
        assert total == recorded["batch_gas"] == (39_065 if label == "no_halt" else 88_644)
        result = profiles[label + "/prefix/17"]
        call = result["wasm_calls"][-1]
        assert call["gas_used"] == total
        counts = Counter(base64.b64decode(q["key"]).decode() for q in result["custom_queries"])
        assert all(n == 1 for n in counts.values())
        if label == "validated":
            assert len(counts) == 60
            for key in ["mimir//HALTTRADING", "mimir//HALTCHAINGLOBAL", "mimir//NODEPAUSECHAINGLOBAL", "ragnarokHeight//"]:
                assert counts[key] == 1
            for pool in profiles[label + "/all-native-pools"]["data"]:
                assert pool["trading_halted"] == report["native_reference"][pool["asset"]]["halted"]
        for pool in recorded["cold"]:
            result = profiles[label + "/cold/" + pool["asset"]]
            assert pool["wasm_gas"] == result["wasm_calls"][-1]["gas_used"]
            assert pool["kv_gas"] == sum(q["gas_used"] for q in result["custom_queries"])
    parents = load("replay-parents.json.gz")
    financials, repeats = {}, defaultdict(list)
    maximum = defaultdict(int)
    count = 0
    for record in rows("endblock-replays.jsonl.xz"):
        candidate, case = record["candidate"], record["case"]
        row = case["summary"]
        key = (row["height"], row["objective"], row["repeat"])
        financials[(candidate, key)] = checks.financial(case)
        repeats[(candidate, row["height"], row["objective"])].append(checks.stable(case["result"]))
        assert case["parent_before"] == parents[str(row["height"])]
        assert len(case["parent_before"]) == 7
        for observation in case["parent_before"].values():
            assert hashlib.sha256(base64.b64decode(observation["response"])).hexdigest() == observation["sha256"]
        assert not row["errors"] and all(0 < g < 2_000_000 for g in row["job_gas"])
        assert row["remaining_native_hedges"] == row["remaining_ledger_hedges"] == 0
        maximum[candidate] = max(maximum[candidate], *row["job_gas"])
        count += 1
    assert count == 36
    assert all(len(r) == 2 and r[0] == r[1] for r in repeats.values())
    for (candidate, key), value in financials.items():
        assert value == financials[("default", key)], (candidate, key)
    assert maximum["validated"] == 1_622_347 and maximum["no-halt"] == 1_622_341
    sim = ROOT.parents[1]
    for root, names in load("source-hashes.json").items():
        path = sim if root == "sim" else sim.parent / "rujira"
        for name, digest in names.items():
            assert hashlib.sha256((path / name).read_bytes()).hexdigest() == digest, name
    for path in ROOT.iterdir():
        if path.is_file():
            checks.privacy(path.read_bytes())
    print("Verified 146 deterministic profiles, 56-pool halt parity, 36 EndBlock replays and path privacy.")


if __name__ == "__main__":
    main()
