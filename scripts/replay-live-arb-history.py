#!/usr/bin/env python3
"""Replay public FIN Arb against retained post-crank states, without committing.

Each scenario starts at a historical committed height and executes the next two
native EndBlocks. It is a counterfactual, not a replay of later signed blocks.
The only replacement is the caller-supplied arb WASM. Funding, queue, pools,
backing, policies, FIN bytecode, and native scheduler limits remain unchanged.
"""
import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path
import time
import urllib.parse
import urllib.request

ARB = "thor1g7cqgq389q738jrwnxhuah0u86t2pwnruvsdq70l7yt6egj6q9jq4kfeqf"
FIN = "thor18wkpr24rha007awldxx5hkyxdtnw5jamnuez9e27y6qy9u0tpkrqukal6t"
SWAP = "thor1prh3ue5nd4he254eyg3vq4lxvzed65afp9prv9qvdl2cwfq6xcnqah3aet"
CALLER = "thor1qr7xydzury7yuvuvc47qtll95a7nqxut8400l6"


def varint(n):
    result = bytearray()
    while n > 127:
        result.append((n & 127) | 128)
        n >>= 7
    result.append(n)
    return bytes(result)


def string_field(n, value):
    value = value.encode()
    return varint(n * 8 + 2) + varint(len(value)) + value


def fields(data):
    def integer(pos):
        value = shift = 0
        while True:
            byte = data[pos]
            pos += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value, pos
            shift += 7
            assert shift <= 64
    pos = 0
    while pos < len(data):
        key, pos = integer(pos)
        if key % 8 == 0:
            value, pos = integer(pos)
        elif key % 8 == 2:
            length, pos = integer(pos)
            value = data[pos:pos + length]
            pos += length
        else:
            raise ValueError("unexpected wire field")
        yield key // 8, value


def balances(wire):
    result = {}
    for tag, coin in fields(wire):
        if tag == 1:
            values = dict(fields(coin))
            result[values[1].decode()] = int(values[2])
    return result


def attributes(event):
    return {a["key"]: a["value"] for a in event.get("attributes", [])}


def stable(value):
    if isinstance(value, list):
        return [stable(v) for v in value]
    if isinstance(value, dict):
        return {k: stable(v) for k, v in value.items()
                if k not in {"diagnostics", "prepare_nanos", "execution_nanos"}}
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rpc", default="http://127.0.0.1:26657")
    parser.add_argument("--wasm", type=Path, required=True)
    parser.add_argument("--history", type=Path, default=Path("examples/live-arb-audit-2026-11-03/history.json.gz"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--heights", help="comma-separated committed heights; default: all audited crank states")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    wasm = args.wasm.resolve()
    digest = hashlib.sha256(wasm.read_bytes()).hexdigest()
    history = json.loads(gzip.decompress(args.history.read_bytes()))
    heights = [int(h) for h in args.heights.split(",")] if args.heights else [r["audit"]["height"] for r in history]
    args.output.mkdir(parents=True, exist_ok=True)

    def query(path, data, height):
        params = urllib.parse.urlencode({"path": json.dumps(path), "data": "0x" + data.hex(), "height": height})
        with urllib.request.urlopen(args.rpc.rstrip("/") + "/abci_query?" + params, timeout=180) as response:
            envelope = json.load(response)
        if "error" in envelope:
            raise RuntimeError(envelope["error"])
        result = envelope["result"]["response"]
        if result.get("code"):
            raise RuntimeError(result.get("log"))
        assert int(result["height"]) == height
        return base64.b64decode(result.get("value") or "")

    def observe(height):
        observations = {}
        for name, path, payload in [
            ("actor_bank", "/cosmos.bank.v1beta1.Query/AllBalances", string_field(1, ARB)),
            ("fin_bank", "/cosmos.bank.v1beta1.Query/AllBalances", string_field(1, FIN)),
            ("swap_bank", "/cosmos.bank.v1beta1.Query/AllBalances", string_field(1, SWAP)),
            ("queue", "/types.Query/SwapQueue", b""),
            ("fin_metadata", "/cosmwasm.wasm.v1.Query/ContractInfo", string_field(1, FIN)),
            ("arb_metadata", "/cosmwasm.wasm.v1.Query/ContractInfo", string_field(1, ARB)),
            ("swap_metadata", "/cosmwasm.wasm.v1.Query/ContractInfo", string_field(1, SWAP)),
        ]:
            raw = query(path, payload, height)
            observations[name] = {"path": path, "request": base64.b64encode(payload).decode(),
                                  "response": base64.b64encode(raw).decode(), "sha256": hashlib.sha256(raw).hexdigest()}
        return observations

    def block_time(height):
        params = urllib.parse.urlencode({"height": height})
        with urllib.request.urlopen(args.rpc.rstrip("/") + "/block?" + params, timeout=30) as response:
            envelope = json.load(response)
        return envelope["result"]["block"]["header"]["time"]

    summaries = []
    for height in heights:
        before = observe(height)
        initial = balances(base64.b64decode(before["actor_bank"]["response"]))
        times = [block_time(height + n) for n in (1, 2)]
        for objective in ["total_rujira_surplus", "fin_surplus"]:
            first = {"execution_height": height + 1, "gas_limit": 1_000_000_000,
                     "block_time": times[0],
                     "overrides": [ARB + ":" + str(wasm)],
                     "executions": [{"contract": FIN, "sender": CALLER, "msg": {"arb": {"objective": objective}}}],
                     "balances": [ARB, FIN, SWAP], "after_queries": [{"contract": ARB, "msg": {"status": {}}}]}
            second = {"gas_limit": 1_000_000_000, "overrides": first["overrides"],
                      "block_time": times[1],
                      "executions": [{"contract": ARB, "sender": CALLER, "msg": {"assert_hedges": {}}}],
                      "balances": [ARB, FIN, SWAP], "after_queries": first["after_queries"]}
            request = {"steps": [first, second]}
            prior = None
            for repetition in range(args.repeat):
                started = time.monotonic()
                result = json.loads(query("/rujira.sim/v1/sequence", json.dumps(request, separators=(",", ":")).encode(), height))
                if prior is not None:
                    assert stable(result) == prior, "nondeterministic replay"
                prior = stable(result)
                one, two = result["steps"]
                assert all(step["overrides"][0]["checksum"] == digest for step in [one, two]), "WASM changed during run"
                jobs = one.get("scheduled", [])
                lots = [attributes(e) for e in one["events"] if e["type"] == "wasm-rujira-fin/arb_lot"]
                receipts = [attributes(e)["native_tx_id"] for e in one["events"] if e["type"] == "wasm" and "native_tx_id" in attributes(e)]
                errors = [j.get("error") for j in jobs if j.get("error")]
                final = {c["denom"]: int(c["amount"]) for c in two["balances"][ARB]}
                delta = {denom: final.get(denom, 0) - initial.get(denom, 0) for denom in initial.keys() | final.keys()}
                owned = [q for q in one["queue_after"] if q.get("tx", {}).get("from_address") == ARB]
                if receipts:
                    assert lots and not errors and not owned
                    assert all(n >= 0 for n in delta.values()), "actor loss"
                    assert two["query_results"][0]["pending_hedges"] == 0
                    for txid in receipts:
                        legs = [attributes(e) for e in one["events"] if e["type"] == "swap" and attributes(e).get("id") == txid]
                        assert len(legs) == 2 and all(leg["from"] == ARB for leg in legs), "missing native settlement legs"
                summary = {"height": height, "objective": objective, "repeat": repetition,
                           "classification": "settled_arbitrage" if receipts else ("job_failure" if errors else "no_certified_profitable_lot"),
                           "job_gas": [j["gas_used"] for j in jobs], "errors": errors,
                           "lots": lots, "native_receipts": receipts, "actor_delta": delta,
                           "queue_count": len(one["queue_before"]), "remaining_native_hedges": len(owned),
                           "remaining_ledger_hedges": two["query_results"][0]["pending_hedges"], "wasm_sha256": digest}
                name = f"{height}-{objective}-{repetition}"
                output = {"summary": summary, "request": request, "parent_before": before, "result": result}
                text = json.dumps(output, sort_keys=True, separators=(",", ":")).replace(str(wasm), "@ARB_WASM@")
                (args.output / (name + ".json.gz")).write_bytes(gzip.compress(text.encode(), mtime=0))
                summaries.append(summary)
                print(height, objective, repetition, summary["classification"], summary["job_gas"], f"{time.monotonic()-started:.1f}s", flush=True)
        after = observe(height)
        assert before == after, "parent state changed"
        (args.output / f"{height}-parent-after.json.gz").write_bytes(gzip.compress(json.dumps(after, sort_keys=True).encode(), mtime=0))
        (args.output / "summary.json").write_text(json.dumps(summaries, indent=2) + "\n")


if __name__ == "__main__":
    main()
