#!/usr/bin/env python3
"""Download and verify a public THORChain snapshot into the isolated sim data tree."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import urllib.request

API = "https://snapshot-api.liquify.com"
ROOT = Path(__file__).resolve().parent.parent

def get_json(url, method="GET"):
    with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=45) as response:
        return json.load(response)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / ".data" / "snapshots")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--id", help="Resume a specific snapshot ID; default latest pruned mainnet snapshot")
    args = parser.parse_args()
    if not 1 <= args.workers <= 32:
        parser.error("workers must be 1..32")
    listing = get_json(API + "/files/by-network/thorchain?type=mainnet-pruned")
    files = [f for f in listing["files"] if f.get("sha256") and (not args.id or f["id"] == args.id)]
    if not files:
        raise SystemExit("No matching snapshot with a published SHA-256")
    metadata = max(files, key=lambda f: f["block_height"])
    name = metadata["display_name"]
    if Path(name).name != name:
        raise SystemExit("Invalid snapshot filename")
    args.directory.mkdir(parents=True, exist_ok=True)
    target = args.directory / name
    provenance = dict(metadata, listing_url=API + "/files/by-network/thorchain?type=mainnet-pruned",
                      source_reference="thornode/scripts/test-sync.sh", fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    (args.directory / (name + ".json")).write_text(json.dumps(provenance, indent=2) + "\n")
    total = metadata["size_bytes"]
    chunk_size = 128 << 20
    parts = args.directory / (name + ".parts")
    parts.mkdir(exist_ok=True)
    url_lock = threading.Lock()
    current = {"url": "", "expires": 0.0}
    def download_url():
        with url_lock:
            if time.monotonic() >= current["expires"]:
                signed = get_json(API + "/files/" + metadata["id"] + "/download-url", "POST")
                current["url"] = next(iter(signed["urls"].values()))
                current["expires"] = time.monotonic() + min(signed.get("expiresInSeconds", 600), 600) - 120
            return current["url"]
    def fetch(index):
        start = index * chunk_size
        end = min(start + chunk_size, total) - 1
        part = parts / f"{index:05d}"
        if part.exists() and part.stat().st_size == end - start + 1:
            return
        temp = part.with_suffix(".partial")
        for attempt in range(4):
            completed = subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location", "--max-time", "480",
                                        "--range", f"{start}-{end}", download_url(), "--output", str(temp)])
            if completed.returncode == 0 and temp.stat().st_size == end - start + 1:
                temp.replace(part)
                print(f"Downloaded {index + 1}/{(total + chunk_size - 1) // chunk_size} ranges", flush=True)
                return
            time.sleep(min(2 ** attempt, 8))
        raise RuntimeError(f"Failed snapshot byte range {start}-{end}")
    if not target.exists():
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(fetch, range((total + chunk_size - 1) // chunk_size)))
        temp = target.with_suffix(target.suffix + ".partial")
        with temp.open("wb") as output:
            for part in sorted(parts.iterdir()):
                if part.suffix == ".partial":
                    continue
                with part.open("rb") as source:
                    while data := source.read(8 << 20):
                        output.write(data)
        temp.replace(target)
    digest = hashlib.sha256()
    with target.open("rb") as source:
        while data := source.read(8 << 20):
            digest.update(data)
    if target.stat().st_size != total or digest.hexdigest() != metadata["sha256"]:
        raise SystemExit("Snapshot size or SHA-256 mismatch; no database has been installed")
    for part in parts.iterdir():
        part.unlink()
    parts.rmdir()
    (args.directory / (name + ".verified")).write_text(digest.hexdigest() + "\n")
    print(target, flush=True)

if __name__ == "__main__":
    main()
