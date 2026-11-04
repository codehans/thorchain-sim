#!/usr/bin/env python3
"""Diagnose unfilled historical probes using their exact query continuation.

This adds read-only after-queries to a discarded replay. It does not certify a
fill or establish absence of economic opportunity outside FIN's bounded probes.
"""
import argparse
import base64
import copy
import gzip
import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request

ARB = "thor1g7cqgq389q738jrwnxhuah0u86t2pwnruvsdq70l7yt6egj6q9jq4kfeqf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rpc", default="http://127.0.0.1:26657")
    parser.add_argument("--replays", type=Path, required=True)
    parser.add_argument("--wasm", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    wasm = args.wasm.resolve()
    digest = hashlib.sha256(wasm.read_bytes()).hexdigest()
    rows = []
    for path in sorted(args.replays.glob("*-total_rujira_surplus-0.json.gz")):
        replay = json.loads(gzip.decompress(path.read_bytes()))
        if replay["summary"]["classification"] != "no_certified_profitable_lot":
            continue
        assert replay["summary"]["wasm_sha256"] == digest
        calls = [c["msg"] for c in replay["result"]["steps"][0]["wasm_calls"]
                 if "arb_quotes" in (c.get("msg") or {})]
        assert len(calls) == 2
        messages = copy.deepcopy(calls)
        # The refinement request transports the first query's sealed snapshot.
        # Reuse it for both probe groups instead of observing post-swap pools.
        messages[0]["arb_quotes"]["continuation"] = messages[1]["arb_quotes"]["continuation"]
        request = json.loads(json.dumps(replay["request"]).replace("@ARB_WASM@", str(wasm)))
        request["steps"][0]["after_queries"] = [{"contract": ARB, "msg": msg} for msg in messages]
        params = urllib.parse.urlencode({
            "path": json.dumps("/rujira.sim/v1/sequence"),
            "height": replay["summary"]["height"],
            "data": "0x" + json.dumps(request, separators=(",", ":")).encode().hex(),
        })
        with urllib.request.urlopen(args.rpc.rstrip("/") + "/abci_query?" + params, timeout=180) as response:
            envelope = json.load(response)
        result = envelope["result"]["response"]
        assert not result.get("code"), result.get("log")
        result = json.loads(base64.b64decode(result["value"]))
        assert all(step["overrides"][0]["checksum"] == digest for step in result["steps"])
        quotes = result["steps"][0]["query_results"]
        assert all(q is not None for q in quotes)
        for quote in quotes:
            quote.pop("continuation", None)
        counts = [len(q["candidates"]) for q in quotes]
        rows.append({"height": replay["summary"]["height"],
                     "priced_probe_counts": counts, "quote_results": quotes})
        print(replay["summary"]["height"], counts, flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"wasm_sha256": digest, "rows": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main()
