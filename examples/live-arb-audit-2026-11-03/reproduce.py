#!/usr/bin/env python3
"""Re-run the documented fixed candidate in private, discarded simulation state.

This demonstrates economic availability after a historical failed crank. It
does not implement the arb planner or reconstruct the later signed blocks.
"""
import argparse
import base64
import gzip
import json
from pathlib import Path
import tempfile
import urllib.parse
import urllib.request

from verify import ROOT, read, verify_witness


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rpc", default="http://127.0.0.1:26657")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    findings = read("findings.json")
    request = read("witness-request.json")
    with tempfile.TemporaryDirectory(prefix="arb-opportunity-") as directory:
        wasm = Path(directory) / "forwarder.wasm"
        wasm.write_bytes(gzip.decompress((ROOT / "diagnostic-forwarder.wasm.gz").read_bytes()))
        request["steps"][0]["overrides"] = [entry.replace("@FORWARDER_WASM@", str(wasm))
                                             for entry in request["steps"][0]["overrides"]]
        params = urllib.parse.urlencode({
            "path": json.dumps("/rujira.sim/v1/sequence"),
            "data": "0x" + json.dumps(request, separators=(",", ":")).encode().hex(),
            "height": findings["profitable_witness"]["committed_height"],
        })
        with urllib.request.urlopen(args.rpc.rstrip("/") + "/abci_query?" + params, timeout=180) as response:
            envelope = json.load(response)
        if "error" in envelope:
            raise SystemExit(str(envelope["error"]))
        query = envelope["result"]["response"]
        if query.get("code"):
            raise SystemExit(query.get("log"))
        result = json.loads(base64.b64decode(query["value"]))
        verify_witness(result, findings)
        # Do not publish the local temporary path in this reviewable result.
        encoded = json.dumps(result, indent=2).replace(str(wasm), "@FORWARDER_WASM@") + "\n"
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded)
    print("Settled the fixed candidate: +0.11767685 USDT; BTC unchanged; no pending native hedge.")


if __name__ == "__main__":
    main()
