#!/usr/bin/env python3
"""Check the recorded live recheck and discarded counterfactual evidence."""
import base64
from collections import Counter, defaultdict
import gzip
import hashlib
import importlib.util
import json
import lzma
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "checks", ROOT.parent / "gas-benchmark-28528658/verify.py")
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


def load(name):
    path = ROOT / name
    raw = gzip.decompress(path.read_bytes()) if name.endswith(".gz") else path.read_bytes()
    return json.loads(raw)


def main():
    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    report, observed = load("results.json"), load("observations.json.gz")
    actor, fin = report["contracts"]["arb"], report["contracts"]["fin"]
    start, end = report["scan_range"]
    rows = [r for r in observed["rows"] if start <= r["height"] <= end]
    assert [r["height"] for r in rows] == list(range(start, end + 1))
    assert observed["checksum"] == report["deployed"]["wasm_sha256"]
    assert observed["code_id"] == report["deployed"]["code_id"] == 210
    assert not observed["sync_info"]["catching_up"]
    assert observed["status"]["pending_hedges"] == 0
    assert observed["balances"]["arb"] == report["current_actor_balances"]
    cranks = [r for r in rows if r["calls"]]
    assert len(cranks) == report["live_delta"]["public_fin_arb_calls"] == 50
    complete = []
    for row in cranks:
        assert len(row["calls"]) == 1
        assert row["calls"][0]["contract"] == fin and row["calls"][0]["code"] == 0
        assert len(row["schedule_adds"]) == 5
        assert not row["lots"] and not row["native_legs"] and not row["receipts"]
        facts = sum(j["sender"] == actor for j in row["successful_jobs"])
        assert facts in (0, 4)
        assert sum(j["sender"] == fin for j in row["successful_jobs"]) == 1
        if facts == 4:
            complete.append(row["height"])
    assert complete == report["live_delta"]["complete_heights"] and len(complete) == 26
    refused = {r["height"] for r in report["live_delta"]["refusals"]}
    assert refused == {r["height"] for r in cranks} - set(complete)
    errors = [e for e in observed["scheduler_log_errors"] if start <= e["height"] <= end]
    assert len(errors) == 96 and len(refused) == 24
    assert all(sum(e["height"] == h and "prepared pool bound" in e["line"]
                   for e in errors) == 1 for h in refused)
    assert all(sum(e["height"] == h and "prepared cohort mismatch" in e["line"]
                   for e in errors) == 3 for h in refused)
    with lzma.open(ROOT / "blocks.jsonl.xz", "rt") as stream:
        blocks = {r["height"]: r for r in map(json.loads, stream)}
    assert all(r["height"] in blocks for r in cranks)
    parents = load("parents.json.gz")
    repeat = defaultdict(list)
    classifications = Counter()
    max_gas = 0
    with lzma.open(ROOT / "replays.jsonl.xz", "rt") as stream:
        cases = list(map(json.loads, stream))
    assert len(cases) == report["counterfactual"]["scenarios"] == 200
    assert len(parents) == report["counterfactual"]["states"] == 50
    for case in cases:
        row, result, req = case["summary"], case["result"], case["request"]
        h = row["height"]
        assert case["parent_before"] == parents[str(h)] and len(parents[str(h)]) == 7
        for obs in parents[str(h)].values():
            assert hashlib.sha256(base64.b64decode(obs["response"])).hexdigest() == obs["sha256"]
        assert row["wasm_sha256"] == report["deployed"]["wasm_sha256"]
        assert result["snapshot_height"] == h
        assert len(result["steps"]) == len(req["steps"]) == 2
        for n, (request, step) in enumerate(zip(req["steps"], result["steps"])):
            assert request["overrides"] == [actor + ":@ARB_WASM@"]
            assert step["overrides"][0]["checksum"] == row["wasm_sha256"]
            assert step["execution_height"] == h + n + 1
            assert len(request["executions"]) == 1
            assert request["executions"][0]["contract"] == (fin if n == 0 else actor)
        jobs = result["steps"][0]["scheduled"]
        assert len(jobs) == 5
        assert row["job_gas"] == [j["gas_used"] for j in jobs]
        assert all(0 < gas < 2_000_000 for gas in row["job_gas"])
        max_gas = max(max_gas, *row["job_gas"])
        assert not row["lots"] and not row["native_receipts"]
        assert not any(row["actor_delta"].values())
        assert row["remaining_native_hedges"] == row["remaining_ledger_hedges"] == 0
        classifications[row["classification"]] += 1
        repeat[(h, row["objective"])].append(checks.stable(result))
    assert all(len(r) == 2 and r[0] == r[1] for r in repeat.values())
    assert dict(classifications) == report["counterfactual"]["classifications"]
    assert max_gas == report["counterfactual"]["max_scheduled_job_gas"] == 1_894_746
    diagnostics = load("quote-diagnostics.json.gz")["rows"]
    assert len(diagnostics) == 28 and all(r["priced_probe_counts"] == [5, 6] for r in diagnostics)
    for path in ROOT.iterdir():
        if path.is_file():
            checks.privacy(path.read_bytes())
    print("Verified 50 live cranks, 200 deterministic counterfactuals, parent invariance and path privacy.")


if __name__ == "__main__":
    main()
