"""Capture a compact, height-pinned public record of the repeated swap tx."""

import base64
import json
import re
import urllib.request
from pathlib import Path

API = "https://thorchain.ibs.team/api"
RPC = "https://thorchain.ibs.team/rpc"
HEIGHT = 29134876
TX = "DD8E0CE53EBE16E4EFD8D761FF77E66831BBD81CABE6E4A0813667CC1C279DB0"
SWAP = "thor1prh3ue5nd4he254eyg3vq4lxvzed65afp9prv9qvdl2cwfq6xcnqah3aet"
VAULT = "thor1hs6wzyk4tf25ujd7lu07hhnkj4tl38m3wpp6qqw50y5r3e3x7zksnvj3qr"
GUSD = "ETH.GUSD-0X056FD409E1D7A124BD7017459DFEA2F387B6D5CD"
USDC = "ETH.USDC-0XA0B86991C6218B36C1D19D4A2E9EB0CE3606EB48"


def get(url, height=None):
    headers = {"x-cosmos-block-height": str(height)} if height is not None else {}
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as response:
        return json.load(response)


def attributes(event):
    return {item["key"]: item["value"] for item in event["attributes"]}


def atomic(coin):
    match = re.match(r"^(\d+)", coin)
    if match is None:
        raise ValueError(f"invalid coin: {coin}")
    return int(match.group(1))


def borrower(height):
    msg = base64.b64encode(json.dumps({"borrower": {"addr": SWAP}}, separators=(",", ":")).encode()).decode()
    return get(f"{API}/cosmwasm/wasm/v1/contract/{VAULT}/smart/{msg}", height)["data"]["current"]


def main():
    tx = get(f"{API}/cosmos/tx/v1beta1/txs/{TX}")["tx_response"]
    block = get(f"{RPC}/block_results?height={HEIGHT}")["result"]
    assert int(tx["height"]) == int(block["height"]) == HEIGHT
    promises = [attributes(event) for event in tx["events"] if event["type"] == "wasm-rujira-thorchain-swap/swap"]
    native = {}
    for event in block["finalize_block_events"]:
        if event["type"] != "swap":
            continue
        row = attributes(event)
        if row.get("from") != SWAP or not row.get("id", "").startswith(TX):
            continue
        if row["emit_asset"].split(" ", 1)[1] == USDC.replace(".", "-", 1):
            native[row["id"]] = atomic(row["emit_asset"])
    assert len(promises) == len(native) == 25
    rows = []
    for index, promise in enumerate(promises):
        txid = TX if index == 0 else f"{TX}-{index}"
        rows.append({
            "native_id": txid,
            "input_atomic": atomic(promise["amount"]),
            "promised_atomic": atomic(promise["min_return"]),
            "maker_fee_atomic": atomic(promise["amm_fee"]),
            "reserve_atomic": atomic(promise["reserve_fee"]),
            "unfloored_quote_atomic": atomic(promise["quote_return"]),
            "native_output_atomic": native[txid],
        })
    pools = {}
    for asset in (GUSD, USDC):
        row = get(f"{API}/thorchain/pool/{asset}", HEIGHT - 1)
        pools[asset] = {key: int(row[key]) for key in ("balance_asset", "balance_rune", "decimals")}
    mimir = get(f"{API}/thorchain/mimir", HEIGHT - 1)
    result = {
        "height": HEIGHT,
        "txhash": TX,
        "swap_contract": SWAP,
        "vault": VAULT,
        "pool_before_height": HEIGHT - 1,
        "pools": pools,
        "native_slip_bps": max(mimir.get(key, default) for key, default in (
            ("SECUREDASSETSLIPMINBPS", 5), ("STABLESLIPMINBPS", 0),
            ("WASMARBSLIPMINBPS", 10), ("L1SLIPMINBPS", 0),
        )),
        "vault_debt_atomic": {str(height): int(borrower(height)) for height in (HEIGHT - 1, HEIGHT, HEIGHT + 14)},
        "rows": rows,
        "sources": {
            "transaction": f"{API}/cosmos/tx/v1beta1/txs/{TX}",
            "native_results": f"{RPC}/block_results?height={HEIGHT}",
            "historical_api": API,
        },
    }
    path = Path(__file__).with_name("facts.json")
    path.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Captured {len(rows)} funded swaps and native receipts at H{HEIGHT}")


if __name__ == "__main__":
    main()
