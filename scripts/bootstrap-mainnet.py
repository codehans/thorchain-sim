#!/usr/bin/env python3
"""Prepare or restore a dedicated nonvalidator node from a verified public snapshot."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import time
import urllib.request
from configured import read_config, inside_root, DEFAULT_CONFIG

ROOT = Path(__file__).resolve().parent.parent
RPC = "https://gateway.liquify.com/chain/thorchain_rpc"
API = "https://gateway.liquify.com/chain/thorchain_api"
STATE_SYNC_PEER = "8c25390487996c8b32e3c0b6defb56e74d337bca@thor-statesync-1.liquify.com:17146"

def read_json(url):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=45) as response:
                return json.load(response)
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)

def update_toml(path, section, key, value):
    text = path.read_text()
    match = re.search(r"(?m)^\[" + re.escape(section) + r"\]\s*$", text) if section else None
    begin = match.end() if match else 0
    next_section = re.search(r"(?m)^\[", text[begin:])
    end = begin + next_section.start() if next_section else len(text)
    block = text[begin:end]
    expression = r"(?m)^" + re.escape(key) + r"\s*=.*$"
    if re.search(expression, block):
        block = re.sub(expression, key + " = " + value, block)
    elif section and not match:
        text += "\n[" + section + "]\n" + key + " = " + value + "\n"
        path.write_text(text)
        return
    else:
        block += "\n" + key + " = " + value + "\n"
    path.write_text(text[:begin] + block + text[end:])

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(os.environ.get("RUJIRA_SIM_CONFIG", DEFAULT_CONFIG)))
    parser.add_argument("--home", type=Path)
    parser.add_argument("--snapshot", type=Path)
    args = parser.parse_args()
    sim_config = read_config(args.config)
    home = (args.home or inside_root(sim_config["node_home"])).resolve()
    if home == Path.home() / ".thornode":
        raise SystemExit("Use a dedicated simulator home; ~/.thornode is never modified")
    binary = inside_root(sim_config["binary"])
    version = read_json(API + "/thorchain/version")
    if version["current"] != sim_config["version"]:
        raise SystemExit(f"Mainnet is now {version['current']}; configured release is {sim_config['version']}")
    if not (home / "config" / "config.toml").exists():
        subprocess.run([str(binary), "init", "rujira-sim", "--chain-id", "thorchain-1", "--home", str(home)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    genesis_path = home / "config" / "genesis.json"
    provenance_path = home / "bootstrap.json"
    if not provenance_path.exists():
        chunk_cache = ROOT / ".data" / "bootstrap"
        chunk_cache.mkdir(parents=True, exist_ok=True)
        def genesis_chunk(index):
            cached = chunk_cache / f"genesis-{index}.json"
            if cached.exists():
                return json.loads(cached.read_text())["result"]
            response = read_json(RPC + f"/genesis_chunked?chunk={index}")
            cached.write_text(json.dumps(response))
            return response["result"]
        first = genesis_chunk(0)
        chunks = [base64.b64decode(first["data"], validate=True)]
        for index in range(1, int(first["total"])):
            chunk = genesis_chunk(index)
            if int(chunk["chunk"]) != index or chunk["total"] != first["total"]:
                raise SystemExit("Genesis chunk metadata changed")
            chunks.append(base64.b64decode(chunk["data"], validate=True))
        genesis = b"".join(chunks)
        if json.loads(genesis)["chain_id"] != "thorchain-1":
            raise SystemExit("Genesis has the wrong chain ID")
        genesis_path.write_bytes(genesis)
        provenance_path.write_text(json.dumps({"genesis_source": RPC + "/genesis_chunked", "genesis_sha256": hashlib.sha256(genesis).hexdigest(),
            "chain_id": "thorchain-1", "release": version, "p2p_source": "configured private THORNode", "persistent_peer": STATE_SYNC_PEER}, indent=2) + "\n")
    config = home / "config" / "config.toml"
    update_toml(config, "rpc", "laddr", '"tcp://127.0.0.1:26657"')
    update_toml(config, "p2p", "laddr", '"tcp://127.0.0.1:26656"')
    update_toml(config, "p2p", "persistent_peers", json.dumps(STATE_SYNC_PEER))
    update_toml(config, "p2p", "seeds", '""')
    update_toml(config, "instrumentation", "prometheus", "false")
    app_config = home / "config" / "app.toml"
    update_toml(app_config, "", "minimum-gas-prices", '"0rune"')
    update_toml(app_config, "", "pruning", '"default"')
    update_toml(app_config, "api", "enable", "false")
    update_toml(app_config, "grpc", "enable", "false")
    update_toml(app_config, "ebifrost", "enable", "false")
    if args.snapshot:
        snapshot = args.snapshot.resolve()
        metadata = json.loads(Path(str(snapshot) + ".json").read_text())
        verified = Path(str(snapshot) + ".verified")
        if not verified.exists() or verified.read_text().strip() != metadata["sha256"]:
            raise SystemExit("Run fetch-snapshot.py to complete checksum verification first")
        if (home / "data" / "application.db").exists():
            raise SystemExit("This home already contains an application database; choose a fresh --home")
        trusted = read_json(RPC + f"/block?height={int(metadata['block_height'])+1}")["result"]
        if trusted["block"]["header"]["chain_id"] != "thorchain-1":
            raise SystemExit("Trusted header has the wrong chain ID")
        (home / "trusted-snapshot-header.json").write_text(json.dumps(trusted, indent=2) + "\n")
        # Accept only regular files/directories under data or wasm. No symlinks,
        # device entries, signer keys, config, absolute paths or parent traversal.
        with tarfile.open(snapshot, "r|gz") as archive:
            for member in archive:
                path = PurePosixPath(member.name)
                if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] not in ("data", "wasm"):
                    raise SystemExit(f"Unexpected snapshot entry: {member.name}")
                if not (member.isdir() or member.isfile()):
                    raise SystemExit(f"Non-regular snapshot entry: {member.name}")
                if path.name == "priv_validator_state.json" or "cs.wal" in path.parts:
                    continue
                archive.extract(member, home, filter="data")
        manifest = json.loads(provenance_path.read_text())
        manifest["snapshot"] = metadata
        manifest["trusted_header_source"] = RPC + f"/block?height={int(metadata['block_height'])+1}"
        provenance_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(home)

if __name__ == "__main__":
    main()
