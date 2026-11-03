#!/usr/bin/env python3
"""Verify the recorded live crank audit and fixed-candidate counterfactual."""
import base64
import collections
import gzip
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
PRIVATE_PATH = re.compile(rb"/(?:Users|home)/[^/\s\x00]+/")


def read(name):
    data = (ROOT / name).read_bytes()
    return json.loads(gzip.decompress(data) if name.endswith(".gz") else data)


def stable(value):
    if isinstance(value, list):
        return [stable(item) for item in value]
    if isinstance(value, dict):
        return {key: stable(item) for key, item in value.items()
                if key not in ("prepare_nanos", "execution_nanos", "diagnostics")}
    return value


def balances(step, address):
    return {coin["denom"]: int(coin["amount"])
            for coin in step["balances"][address]}


def verify_witness(result, findings):
    witness = findings["profitable_witness"]
    actor = findings["contracts"]["arb"]
    usd = "tron-usdt-tr7nhqjekqxgtci8q8zy4pl8otszgjlj6t"
    assert result["snapshot_height"] == witness["committed_height"]
    assert [step["execution_height"] for step in result["steps"]] == witness["execution_heights"]
    first, second = result["steps"]
    assert len(first["queue_before"]) == witness["queue_entries_before_job"]
    assert len(first["scheduled"]) == 1
    job = first["scheduled"][0]
    assert job["sender"] == actor and not job.get("error")
    # JSON field order can change parser gas in a portable reproduction.
    assert 0 < job["gas_used"] < witness["native_job_limit"]
    for step in result["steps"]:
        bank = balances(step, actor)
        assert bank["btc-btc"] == int(witness["arb_btc_before_and_after"])
        assert bank[usd] == int(witness["arb_usdt_after"])
        assert bank[usd] - int(witness["arb_usdt_before"]) == witness["net_usdt_profit_atoms"] > 0
        assert not any(swap["tx"]["from_address"] == actor or swap["destination"] == actor
                       for swap in step.get("queue_after", []))
    receipts = []
    for event in first["events"]:
        attributes = {item["key"]: item["value"] for item in event.get("attributes", [])}
        if event["type"] == "refund":
            assert attributes.get("from") != actor
        if event["type"] == "swap" and attributes.get("from") == actor:
            receipts.append(attributes)
    assert len(receipts) == witness["native_swap_legs"] == 2
    assert all(item["id"] == witness["native_tx_id"] for item in receipts)
    assert all(int(item["swap_slip"]) == witness["native_min_slip_bps_each_leg"] for item in receipts)
    assert receipts[-1]["emit_asset"].startswith(str(witness["native_usdt_return_atoms"]) + " ")
    assert not second.get("scheduled")


def privacy(data, depth=0):
    assert not PRIVATE_PATH.search(data), "local user path in evidence"
    if depth >= 5:
        return
    if data.startswith(b"\x1f\x8b"):
        privacy(gzip.decompress(data), depth + 1)
        return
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


def main():
    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    findings = read("findings.json")
    history = read("history.json.gz")
    assert len(history) == findings["observed"]["crank_blocks"] == 64
    errors = collections.Counter(row["audit"]["first_fact_error"] for row in history)
    assert errors == {
        "Generic error: prepared queue bound: execute wasm contract failed": 27,
        "Generic error: opaque market may settle in this block: execute wasm contract failed": 37,
    }
    assert sum(len(row["audit"]["fin_endblock_jobs"]) for row in history) == 64
    assert all(not row["audit"]["successful_fact_jobs"] and not row["audit"]["arb_lots"]
               and not row["audit"]["native_swaps_from_arb"] for row in history)
    first, second = read("witness-1.json.gz"), read("witness-2.json.gz")
    verify_witness(first, findings)
    verify_witness(second, findings)
    assert first["steps"][0]["scheduled"][0]["gas_used"] == findings["profitable_witness"]["scheduled_job_gas"]
    assert stable(first) == stable(second)
    baseline = read("native-baseline.json.gz")
    swap = findings["contracts"]["swap"]
    assert all(old["balances"][swap] == new["balances"][swap]
               for old, new in zip(baseline["steps"], first["steps"]))
    before, after = read("parent-before.json.gz"), read("parent-after.json.gz")
    assert before == after and len(before) == 15
    for observation in before.values():
        assert hashlib.sha256(base64.b64decode(observation["response"])).hexdigest() == observation["sha256"]
    native_code = base64.b64decode(read("deployed-code-208.json.gz")["data"])
    assert hashlib.sha256(native_code).hexdigest() == findings["code_sha256"]["deployed_arb"]
    forwarder = gzip.decompress((ROOT / "diagnostic-forwarder.wasm.gz").read_bytes())
    assert hashlib.sha256(forwarder).hexdigest() == findings["code_sha256"]["diagnostic_forwarder"]
    for path in ROOT.iterdir():
        if path.is_file():
            privacy(path.read_bytes())
    print("64 actual refusals; profitable native settlement; deterministic repeats; 15 unchanged parent observations; checksums and path privacy verified.")


if __name__ == "__main__":
    main()
