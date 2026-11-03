#!/usr/bin/env python3
"""Validate the saved complete-state replay evidence without a running node."""
import base64
import gzip
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
IGNORED = {"diagnostics", "prepare_nanos", "execution_nanos"}


def load(name):
    data = (ROOT / name).read_bytes()
    if name.endswith(".gz"):
        data = gzip.decompress(data)
    return json.loads(data)


def normalized(value):
    if isinstance(value, dict):
        return {k: normalized(v) for k, v in value.items() if k not in IGNORED}
    if isinstance(value, list):
        return [normalized(v) for v in value]
    return value


def scan(data, depth=0):
    assert depth < 12, "unexpected encoding nesting"
    assert not re.search(rb"/(?:Users|home)/[^/\s]+/", data), "local user path"
    if data.startswith(b"\x1f\x8b"):
        scan(gzip.decompress(data), depth + 1)
    for candidate in re.findall(rb'"([A-Za-z0-9+/]{24,}={0,2})"', data):
        try:
            decoded = base64.b64decode(candidate, validate=True)
        except ValueError:
            continue
        scan(decoded, depth + 1)


def main():
    manifest = (ROOT / "SHA256SUMS").read_text().splitlines()
    for line in manifest:
        digest, name = line.split("  ", 1)
        data = (ROOT / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest, name
    for path in ROOT.iterdir():
        if path.is_file():
            scan(path.read_bytes())

    before = load("parent-before.json.gz")
    after = load("parent-after.json.gz")
    assert before["height"] == after["height"] == 28516840
    assert before["response_sha256"] == after["response_sha256"]
    assert len(before["response_sha256"]) == 15
    assert {k: v for k, v in before.items() if k != "captured_utc"} == {
        k: v for k, v in after.items() if k != "captured_utc"
    }
    baseline = load("baseline.json.gz")
    summary = load("results.json")
    mimirs = {r["key"]: r.get("value", 0) for r in before["mimirs"]["mimirs"]}
    assert mimirs["WASMDEPLOYENABLED"] == 1
    assert mimirs["HALTWASMGLOBAL"] == 0
    assert mimirs["HALTBTCTRADING"] == mimirs["HALTBTCCHAIN"] == 1
    assert mimirs["WASMARBSLIPMINBPS"] == 0
    for name, objective in [("default", "total_rujira_surplus"), ("fin_surplus", "fin_surplus")]:
        request = load(name + "-request.json")
        assert not request["steps"][0].get("policy_overrides")
        assert request["steps"][0]["executions"][0]["msg"]["arb"]["objective"] == objective
        assert request["steps"][0]["instantiations"][0]["msg"]["max_queue"] == 128
        first = load(name + "-1.json.gz")
        second = load(name + "-2.json.gz")
        assert normalized(first) == normalized(second)
        assert first["snapshot_height"] == 28516840
        assert len(first["steps"]) == 2
        for index, step in enumerate(first["steps"]):
            assert step["execution_height"] == 28516841 + index
            assert len(step["queue_before"]) == len(step["queue_after"]) == 172
            assert step["queue_before"] == step["queue_after"] == baseline["steps"][index]["queue_after"]
            assert step["balances"] == baseline["steps"][index]["balances"]
            assert step["query_results"] == baseline["steps"][index]["query_results"]
            assert step["query_results"][0]["pending_hedges"] == 0
            assert not step["query_results"][0]["claimed_pools"]
            assert not any(e["type"] == "swap" for e in step["events"])
        jobs = first["steps"][0]["scheduled"]
        expected_fin_gas = 136678 if name == "default" else 136673
        assert [j["gas_used"] for j in jobs] == [465800, 31346, 31346, 31346, expected_fin_gas]
        assert "prepared queue bound" in jobs[0]["error"]
        assert all("not found" in job["error"] for job in jobs[1:4])
        assert not jobs[4].get("error")
        assert all(j["gas_used"] < 2000000 for j in jobs)
        assert not first["steps"][1].get("scheduled")
        preparations = first["steps"][0]["preparations"]
        assert [p["checksum"] for p in preparations if p["kind"] == "store_code"] == [
            summary["artifacts"]["fin"], summary["artifacts"]["thorchain_arb"]
        ]
    print("Evidence checks pass: two deterministic objectives; bounded refusal; no fills or hedges; 15 parent observations unchanged.")


if __name__ == "__main__":
    main()
