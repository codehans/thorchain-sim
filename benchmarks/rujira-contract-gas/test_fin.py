import copy
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import fin


def sample_rows():
    rows = {}
    for case in fin.CASES:
        if case.startswith("book-"):
            n = int(case.split("-")[1])
            outcome = {"base": n, "quote": n, "sha256": "book"}
        elif case.startswith("ccl-"):
            outcome = {"positions": int(case.split("-")[1]), "lp_sha256": "positions"}
        elif case.startswith("arb-"):
            outcome = {"arbs": int(case == "arb-cross")}
        else:
            outcome = {"spent": 100, "received": 50, "fee_balance": "1", "trades": 1,
                       "maker_queries": int(case == "maker-true")}
        rows[case] = {"gas": 100, "limit": 200, "times_ns": list(range(1, 11)), "outcome": outcome}
    return rows


def log(rows):
    return "\n".join("FIN_GAS " + json.dumps(dict(case=k, **r)) for k, r in rows.items())


class FINTest(unittest.TestCase):
    def test_operations_require_each_scaled_order_and_tracking_count(self):
        counts = {"tracking-book": "tracking_levels", "tracking-fill": "filled_orders",
                  "batch-place": "orders", "batch-update": "orders"}
        rows = {}
        for case in fin.OPS_CASES:
            family, _, n = case.rpartition("-")
            outcome = {counts[family]: int(n)} if family in counts else {"observed": True}
            rows[case] = {"gas": 100, "limit": 200, "times_ns": list(range(1, 11)),
                          "outcome": outcome}
        parsed = fin.parse(log(rows), fin.OPS_CASES)
        self.assertEqual(len(fin.combine(parsed, parsed, fin.OPS_CASES)), 26)
        rows["tracking-fill-100"]["outcome"]["filled_orders"] = 99
        with self.assertRaisesRegex(ValueError, "missing measured orders"):
            fin.parse(log(rows), fin.OPS_CASES)

    def test_requires_full_depth_and_observed_work(self):
        for case, key, wrong in (("book-255", "quote", 63), ("ccl-200", "positions", 2),
                                 ("maker-true", "maker_queries", 0), ("arb-cross", "arbs", 0),
                                 ("small-128", "received", 49)):
            rows = sample_rows()
            rows[case]["outcome"][key] = wrong
            with self.subTest(case=case), self.assertRaises(ValueError):
                fin.parse(log(rows))

    def test_truncated_or_repeated_cases_do_not_pass(self):
        lines = log(sample_rows()).splitlines()
        for bad in (lines[:-1], lines + lines[:1]):
            with self.assertRaises(ValueError):
                fin.parse("\n".join(bad))

    def test_timing_samples_are_pooled_but_gas_and_outcomes_must_repeat(self):
        a = fin.parse(log(sample_rows()))
        b = copy.deepcopy(a)
        b["book-255"]["times_ns"] = list(range(11, 21))
        result = fin.combine(a, b)["book-255"]
        self.assertAlmostEqual(result["median_ms"], 10.5 / 1e6)
        self.assertAlmostEqual(result["p95_ms"], 19 / 1e6)
        b["book-255"]["gas"] += 1
        with self.assertRaises(ValueError):
            fin.combine(a, b)
        b["book-255"]["gas"] -= 1
        b["book-255"]["outcome"]["sha256"] = "different"
        with self.assertRaises(ValueError):
            fin.combine(a, b)

    def test_changed_outcome_is_saved_for_review_without_a_gas_delta(self):
        baseline = fin.combine(sample_rows(), sample_rows())
        candidate = copy.deepcopy(baseline)
        candidate["ccl-10"]["outcome"]["lp_sha256"] = "changed"
        meta = {"node_version": "test", "artifacts": {
            "baseline": {"source": "live"}, "candidate": {"source": "next"}}}
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            dest = Path(tmp)
            with self.assertRaises(SystemExit) as exit_code:
                fin.compare(baseline, candidate, meta, dest)
            self.assertEqual(exit_code.exception.code, 2)
            rows = json.loads((dest / "comparison.json").read_text())
            self.assertIsNone(rows["ccl-10"]["gas_change_pct"])
            self.assertEqual(rows["ccl-2"]["gas_change_pct"], 0)
            self.assertIn("Review", (dest / "comparison.md").read_text())
