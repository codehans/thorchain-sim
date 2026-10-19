#!/usr/bin/env python3
"""Match the local committed application hash to a public mainnet block header."""
import argparse
import base64
import json
import time
import urllib.error
from pathlib import Path
import urllib.request

def read_json(url):
    # A caught-up local node can commit H before the public gateway publishes
    # H+1, whose header carries H's app hash. Retry that availability race.
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=12) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            time.sleep(2)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", default="http://127.0.0.1:26657")
    parser.add_argument("--trusted", default="https://gateway.liquify.com/chain/thorchain_rpc")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    local = read_json(args.local + "/abci_info")["result"]["response"]
    height = int(local["last_block_height"])
    if height < 1:
        raise SystemExit("The local node has no committed mainnet state")
    header_result = read_json(args.trusted + f"/block?height={height+1}")["result"]
    header = header_result["block"]["header"]
    if header["chain_id"] != "thorchain-1":
        raise SystemExit("Public header has the wrong chain ID")
    local_hash = base64.b64decode(local["last_block_app_hash"]).hex().upper()
    if local_hash != header["app_hash"].upper():
        raise SystemExit(f"Application hash mismatch at H{height}: local={local_hash} public={header['app_hash']}")
    status = read_json(args.local + "/status")["result"]
    result = {"verified_height": height, "app_hash": local_hash, "chain_id": header["chain_id"],
              "header_source": args.trusted + f"/block?height={height+1}", "header_block_hash": header_result["block_id"]["hash"],
              "local_release": local["version"], "catching_up": status["sync_info"]["catching_up"],
              "status_height": int(status["sync_info"]["latest_block_height"])}
    encoded = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded)
    print(encoded, end="")

if __name__ == "__main__":
    main()
