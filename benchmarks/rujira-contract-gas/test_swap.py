"""Small offline checks for the native Swap result reader and version guard."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import arb
import swap


def mixed_log():
    result = {
        "trader_received": "500", "trader_spent": "250", "extra_order_filled": [],
        "trade_sources": ["fixed", "oracle", "ccl", "maker"], "balances": {"trader": "500rune"},
    }
    settlement = {"maker_remaining": 0, "native_maker_swaps": 1, "queue_after": 25,
                  "balances": {"trader": "500rune"}}
    return "\n".join([
        "MIXED_FIN quote_gas=100",
        "MIXED_FIN direction=reverse input=8000000000 extra_orders=0 queue_entries=49 "
        "gas=800 trades=4 spent=250 received=500",
        "MIXED_FIN_OUTCOME json=" + json.dumps(result),
        "MIXED_SWAP queue_entries=49 lifecycle_gas=1500 maker_execute_gas=250 maker_swap_events=1 "
        "native_maker_swaps=1 queue_before=49 queue_after=25 maker_remaining=0",
        "MIXED_SWAP_OUTCOME json=" + json.dumps(settlement),
    ])


def sample_rows():
    rows = {name: {"gas": 10} for name in swap.CASES}
    for name in swap.TRADES:
        n = 8 if name == "burst-8" else 1
        rows[name].update(control=2, maker_gas=7, trades=n, lots=[{}] * n,
                          hedges=2 if name == "two-pool" else n,
                          slices={"depth-32": 32, "depth-63": 63}.get(name, n))
        if name.startswith("vault-"):
            rows[name].update(borrows=1, debt_before=15, debt_after="0", repay_control=1, repay_gas=4)
    for name in swap.QUOTE:
        if name.endswith("-next"):
            rows[name]["quoted"] = True
        else:
            rows[name].update(output="rune" if name.startswith("sell") else "btc-btc",
                              depth=int(name.split("-")[-1]), ladder="a" * 64)
    rows["book-20"].update(status="ok", base=20, quote=20, levels="c" * 64)
    rows["book-255"] = {"status": "tier-bound"}
    return rows


def maker_log(rows):
    return "\n".join("SWAP_GAS " + json.dumps({"case": case, **values})
                     for case, values in rows.items() if case not in swap.MIXED)


class SwapTest(unittest.TestCase):
    def test_queue_may_retain_unrelated_swaps(self):
        row = swap.parse_mixed("swap-reverse49", mixed_log())
        self.assertEqual(25, row["settlement"]["queue_after"])
        self.assertEqual((800, 1500, 250), (row["fin_gas"], row["gas"], row["maker_gas"]))

    def test_reject_missing_duplicate_or_unsettled_measurements(self):
        log = mixed_log()
        for malformed in (log + "\n" + log, log.replace("MIXED_FIN_OUTCOME", "MISSING"),
                          log.replace("maker_remaining=0", "maker_remaining=1"),
                          log.replace("queue_before=49", "queue_before=9"),
                          log.replace("native_maker_swaps=1", "native_maker_swaps=0"),
                          log.replace('"oracle"', '"fixed"')):
            with self.assertRaises(ValueError):
                swap.parse_mixed("swap-reverse49", malformed)

    def test_incomplete_or_duplicate_workload(self):
        rows = sample_rows()
        log = maker_log(rows)
        self.assertEqual(len(swap.TRADES + swap.QUOTE + swap.BOOK), len(swap.parse_swap(log)))
        for malformed in (log + "\n" + log, log.split("\n", 1)[1]):
            with self.assertRaises(ValueError):
                swap.parse_swap(malformed)

    def test_unpaid_debt_or_partial_burst(self):
        for case, field, value in (("vault-30", "debt_after", "1"), ("vault-buy", "debt_before", 0),
                                   ("burst-8", "trades", 7), ("sell", "hedges", 0),
                                   ("two-pool", "maker_gas", 0)):
            rows = sample_rows()
            rows[case][field] = value
            with self.assertRaises(ValueError):
                swap.parse_swap(maker_log(rows))

    def test_unavailable_book_is_never_zero_gas(self):
        before = sample_rows()
        after = copy.deepcopy(before)
        after["book-255"] = {"status": "ok", "gas": 50, "base": 63, "quote": 63, "levels": "a" * 64}
        after["buy-next"]["quoted"] = False
        after["vault-30"]["after_repay"] = "900btc-btc"
        after["buy"]["gas"] = 11
        diff = swap.compare(before, after)
        self.assertEqual(10, diff["buy"]["metrics"]["gas"]["change_pct"])
        self.assertIsNone(diff["book-255"]["metrics"]["gas"]["baseline"])
        self.assertIsNone(diff["book-255"]["metrics"]["gas"]["change_pct"])
        self.assertEqual(["quoted"], diff["buy-next"]["changes"])
        self.assertEqual(["after_repay"], diff["vault-30"]["changes"])
        self.assertIn("status", diff["book-255"]["changes"])

    def test_profile_only_updates_temporary_mock(self):
        with tempfile.TemporaryDirectory() as tmp:
            node = Path(tmp)
            (node / "app").mkdir()
            source = node / "app/simulation_mixed_liquidity_test.go"
            original = '\tnode.Version = "1.2.3"\n'
            source.write_text(original)
            mapping, info = swap.overlay(node, node, "1.2.4")
            self.assertTrue(info["validator_override"])
            self.assertEqual(original, source.read_text())
            self.assertIn('"1.2.4"', (node / source.name).read_text())
            self.assertEqual(str(node / source.name), mapping[str(source)])

    def test_configured_profile_can_overlay_the_public_mixed_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            node = Path(tmp) / "thornode"
            node.mkdir()
            stage = Path(tmp) / "stage"
            stage.mkdir()
            mapping, info = swap.overlay(stage, node, "3.22.0")
            self.assertIn(str(node / "app/simulation_mixed_liquidity_test.go"), mapping)
            self.assertEqual(64, len(info["mixed_original"]))

    def test_mixed_report_does_not_assume_deployment_provenance(self):
        rows = {case: {"metrics": {"gas": {"baseline": 10, "candidate": 11,
                                          "change_pct": 10.0}}, "changes": []}
                for case in swap.MIXED}
        meta = {"node_version": "test", "artifacts": {
            "baseline": {"source": "source-built control"},
            "candidate": {"source": "experimental Wasm"}}}
        report = swap.render_mixed(rows, meta)
        self.assertIn("Baseline source-built control", report)
        self.assertIn("Comparison experimental Wasm", report)
        self.assertIn("| Baseline gas | Comparison gas |", report)
        self.assertNotIn("Deployed gas", report)

    def test_mismatched_runtime_fails_before_build(self):
        with self.assertRaisesRegex(SystemExit, "No run started"):
            arb.verify_profile("wrong-version")


if __name__ == "__main__":
    unittest.main()
