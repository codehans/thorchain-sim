"""Replay the historical quote arithmetic and the proposed route admission rule."""

import json
from pathlib import Path


def native_lower_bound(input_amount, input_depth, output_depth, decimals, slip_bps):
    if not input_amount or not input_depth or not output_depth:
        raise ValueError("empty native route")
    total = input_amount + input_depth
    ordinary = input_amount * input_depth * output_depth // (total * total)
    gross = input_amount * output_depth // total
    # Same conservative rounding as rujira-native-swap-quote.
    fee_share = (input_amount * output_depth * slip_bps + 9999) // 10000
    artificial = gross - fee_share // total
    precision = 10 ** (8 - decimals)
    return min(ordinary, artificial) // precision * precision


def main():
    path = Path(__file__).with_name("facts.json")
    facts = json.loads(path.read_text())
    pools = list(facts["pools"].values())
    source, target = pools
    rows = facts["rows"]
    first = rows[0]
    slip = facts["native_slip_bps"]
    rune = native_lower_bound(first["input_atomic"], source["balance_asset"], source["balance_rune"], source["decimals"], slip)
    certified = native_lower_bound(rune, target["balance_rune"], target["balance_asset"], target["decimals"], slip)
    ordinary_rune = first["input_atomic"] * source["balance_asset"] * source["balance_rune"] // (first["input_atomic"] + source["balance_asset"]) ** 2
    ordinary_output = ordinary_rune * target["balance_rune"] * target["balance_asset"] // (ordinary_rune + target["balance_rune"]) ** 2
    assert ordinary_output == first["unfloored_quote_atomic"]
    assert all(row["input_atomic"] == first["input_atomic"] for row in rows[:-1])
    assert len({row["promised_atomic"] for row in rows[:-1]}) == 1
    assert len({row["native_id"] for row in rows}) == len(rows)
    old_paid = sum(row["promised_atomic"] + row["maker_fee_atomic"] for row in rows)
    received = sum(row["native_output_atomic"] for row in rows)
    required = first["promised_atomic"] + first["maker_fee_atomic"] + first["reserve_atomic"]
    assert certified < required
    # The new quote caps the maker payout at the certified native lower bound
    # less the same fee and reserve. The route guard admits at most one hedge
    # until the pool advances. This is conditional on the same first-leg input
    # and native ordering, not a claim to reconstruct a signed future tx.
    new_payout = min(first["promised_atomic"], certified - first["maker_fee_atomic"] - first["reserve_atomic"])
    assert new_payout > 0
    result = {
        "height": facts["height"],
        "historical_funded_hedges": len(rows),
        "historical_paid_plus_maker_fee_atomic": old_paid,
        "historical_native_output_atomic": received,
        "historical_shortfall_atomic": old_paid - received,
        "first_old_payout_plus_fee_atomic": first["promised_atomic"] + first["maker_fee_atomic"],
        "first_native_output_atomic": first["native_output_atomic"],
        "first_old_shortfall_atomic": first["promised_atomic"] + first["maker_fee_atomic"] - first["native_output_atomic"],
        "preblock_ordinary_quote_atomic": ordinary_output,
        "preblock_certified_output_atomic": certified,
        "old_required_native_atomic": required,
        "new_max_payout_atomic": new_payout,
        "new_first_margin_if_same_native_order_atomic": first["native_output_atomic"] - new_payout - first["maker_fee_atomic"],
        "new_same_pool_hedges_admissible_before_endblock": 1,
        "vault_debt_atomic": facts["vault_debt_atomic"],
        "scope": "historical events plus exact integer quote arithmetic; not a full-state future transaction replay",
    }
    Path(__file__).with_name("results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
