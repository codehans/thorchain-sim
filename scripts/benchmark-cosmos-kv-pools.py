#!/usr/bin/env python3
"""Measure two real arb WASMs through the simulator-only Cosmos CustomQuery."""
import argparse
import base64
from collections import Counter
import csv
import gzip
import hashlib
import importlib.util
import json
import lzma
from pathlib import Path
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("wire", ROOT / "scripts/replay-live-arb-history.py")
wire = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wire)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--height", type=int, default=28529669)
    parser.add_argument("--no-halt", type=Path, required=True)
    parser.add_argument("--validated", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rpc", default="http://127.0.0.1:26657")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    def query(path, data):
        params = urllib.parse.urlencode({"path": json.dumps(path), "height": args.height,
                                        "data": "0x" + data.hex()})
        with urllib.request.urlopen(args.rpc + "/abci_query?" + params, timeout=180) as f:
            envelope = json.load(f)
        assert "error" not in envelope, envelope.get("error")
        response = envelope["result"]["response"]
        assert not response.get("code"), response.get("log")
        assert int(response["height"]) == args.height
        return base64.b64decode(response.get("value") or "")

    # This node's subspace RPC returns live values even with an older height.
    # Use it only to discover names, then pin every value with individual reads.
    discovered = {}
    for name, prefix in [("pools", b"pool/"), ("mimir", b"mimir/")]:
        discovered[name] = sorted(dict(wire.fields(pair))[1] for _, pair in
                                  wire.fields(query("/store/thorchain/subspace", prefix)))

    def observe():
        result = {name: base64.b64encode(json.dumps({key.decode(): base64.b64encode(
            query("/store/thorchain/key", key)).decode() for key in keys}, sort_keys=True).encode()).decode()
                  for name, keys in discovered.items()}
        result.update({name: base64.b64encode(query(path, data)).decode() for name, path, data in [
            ("actor_bank", "/cosmos.bank.v1beta1.Query/AllBalances", wire.string_field(1, wire.ARB)),
            ("actor_metadata", "/cosmwasm.wasm.v1.Query/ContractInfo", wire.string_field(1, wire.ARB)),
        ]})
        return result

    before = observe()
    all_pools = []
    for key, encoded in json.loads(base64.b64decode(before["pools"])).items():
        value = base64.b64decode(encoded)
        if not value:
            continue
        native = dict(wire.fields(value))
        asset = dict(wire.fields(native[3]))
        chain, symbol = asset[1].decode(), asset[2].decode()
        if any(asset.get(n, 0) for n in (4, 5, 6)) or chain == "THOR" and symbol not in ("RUJI", "TCY"):
            continue
        all_pools.append({"asset": chain + "." + symbol, "status": native.get(5, 0),
                          "key": key, "value_bytes": len(value)})
    with lzma.open(ROOT / "examples/mainnet-recheck-2026-11-04-1212/replays.jsonl.xz", "rt") as f:
        original = next(json.loads(line) for line in f
                        if f'"height":{args.height},' in line and '"objective":"total_rujira_surplus"' in line
                        and '"repeat":0,' in line)
    queries = [c["msg"]["arb_quotes"] for c in original["result"]["steps"][0]["wasm_calls"]
               if "arb_quotes" in c.get("msg", {})]
    context = dict(wire.fields(base64.b64decode(queries[1]["continuation"])))
    core = sorted(json.loads(context[3])["pools"])
    assert len(core) == 17
    records, report = [], {"height": args.height, "core_assets": core, "native_pools": all_pools, "candidates": {}}

    def run(name, request):
        previous = None
        for repetition in range(2):
            result = json.loads(query("/rujira.sim/v1/query", json.dumps(request, separators=(",", ":")).encode()))
            normalized = wire.stable(result)
            assert previous is None or previous == normalized, "nondeterministic probe"
            previous = normalized
            text = json.dumps({"name": name, "repeat": repetition, "request": request, "result": result},
                              sort_keys=True, separators=(",", ":"))
            for label, path in [("NO_HALT", args.no_halt), ("VALIDATED", args.validated)]:
                text = text.replace(str(path.resolve()), "@" + label + "_WASM@")
            records.append(json.loads(text))
        return result

    baseline = run("native-pools", {"contract": wire.ARB, "gas_limit": 1_000_000_000,
        "native_probes": [{"path": "/types.Query/Pool", "data": base64.b64encode(wire.string_field(1, p["asset"])).decode()}
                          for p in all_pools]})
    native = {}
    native_traces = [q for q in baseline["native_queries"] if q["path"] == "/types.Query/Pool"]
    assert len(native_traces) == len(all_pools)
    for pool, probe, trace in zip(all_pools, baseline["native_probe_results"], native_traces):
        assert not probe.get("error"), probe
        fields = dict(wire.fields(base64.b64decode(probe["response"])))
        native[pool["asset"]] = {"halted": bool(fields.get(24, 0)), "gas": trace["gas_used"],
                                 "probe_total_gas": probe["gas_used"]}
    report["native_reference"] = native

    for label, wasm in [("no_halt", args.no_halt), ("validated", args.validated)]:
        def profile(name, assets):
            request = {"contract": wire.ARB, "overrides": [wire.ARB + ":" + str(wasm.resolve())],
                       "msg": {"sim_pool_load": {"assets": assets}}, "gas_limit": 1_000_000_000}
            result = run(label + "/" + name, request)
            calls = [c for c in result["wasm_calls"] if c["kind"] == "query" and c["depth"] == 0]
            assert len(calls) == 1
            return calls[0]["gas_used"], result

        empty, _ = profile("empty", [])
        cold = []
        for asset in core:
            gas, result = profile("cold/" + asset, [asset])
            cold.append({"asset": asset, "wasm_gas": gas, "increment_above_empty": gas - empty,
                         "kv_gas": sum(q["gas_used"] for q in result["custom_queries"]),
                         "kv_queries": result["custom_queries"]})
        prior, marginal = empty, []
        for size in range(1, len(core) + 1):
            total, result = profile("prefix/" + str(size), core[:size])
            marginal.append({"asset": core[size - 1], "wasm_marginal_gas": total - prior})
            prior = total
        counts = Counter(base64.b64decode(q["key"]).decode() for q in result["custom_queries"])
        assert all(n == 1 for n in counts.values()), "cache did not deduplicate native reads"
        wide_gas, wide = profile("all-native-pools", [p["asset"] for p in all_pools])
        if label == "validated":
            for observed in wide["data"]:
                assert observed["trading_halted"] == native[observed["asset"]]["halted"], observed
        report["candidates"][label] = {"wasm_sha256": hashlib.sha256(wasm.read_bytes()).hexdigest(),
            "empty_query_gas": empty, "cold": cold, "batch_gas": prior, "marginal": marginal,
            "batch_kv_queries": result["custom_queries"], "all_native_pools_gas": wide_gas,
            "all_native_results": wide["data"]}
        print(label, "batch", prior, "cold", min(c["wasm_gas"] for c in cold), max(c["wasm_gas"] for c in cold), flush=True)
    after = observe()
    report["parent_observations_unchanged"] = before == after
    report["native_halted_count"] = sum(p["halted"] for p in native.values())
    report["scenario_count"] = len(records)
    (args.output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    with (args.output / "per-pool-gas.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow(["pool", "no_halt_cold_total", "validated_cold_total", "no_halt_batch_marginal", "validated_batch_marginal"])
        for n, asset in enumerate(core):
            a, b = report["candidates"]["no_halt"], report["candidates"]["validated"]
            writer.writerow([asset, a["cold"][n]["wasm_gas"], b["cold"][n]["wasm_gas"],
                             a["marginal"][n]["wasm_marginal_gas"], b["marginal"][n]["wasm_marginal_gas"]])
    with (args.output / "kv-query-gas.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow(["pool", "key", "native_sdk_gas", "value_bytes", "found"])
        for pool in report["candidates"]["validated"]["cold"]:
            for q in pool["kv_queries"]:
                writer.writerow([pool["asset"], base64.b64decode(q["key"]).decode(), q["gas_used"], q["value_bytes"], q["found"]])
    (args.output / "parents.json.gz").write_bytes(gzip.compress(json.dumps({"before": before, "after": after}, sort_keys=True).encode(), mtime=0))
    with lzma.open(args.output / "profiles.jsonl.xz", "wt", preset=9) as f:
        for row in records:
            f.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
    assert before == after, "parent observations changed: " + ", ".join(k for k in before if before[k] != after[k])


if __name__ == "__main__":
    main()
