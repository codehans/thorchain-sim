"""Check the Arb runner without a THORNode checkout or any Wasm."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import arb


def rows_for_tests():
    rows = []
    for case, n in arb.CASES.items():
        queue = {"queue-1": 1, "queue-9": 9, "queue-49": 49, "busy": 48}.get(case, 0)
        for start in range(0, n, 2):
            markets = min(n - start, 2)
            fills = {"flat": 0, "unfunded": 0, "shared": 1}.get(case, markets)
            rows.append(dict(case=case, step=start // 2 + 1, markets=markets,
                             jobs=[20] * (5 * markets), job_limit=50,
                             scheduled_gas=100 * markets, control_gas=25,
                             native_gas=50, total_gas=50 + 100 * markets,
                             queue_before=queue, queue_after=0, trader="1btc-btc" if queue else "",
                             delta_denom="btc-btc" if case == "reverse" else "rune",
                             lots=[{"offer": "1rune"}] * fills, arb_delta=str(fills),
                             market_balances=["2rune"] * markets))
    return rows


def log(rows):
    return "\n".join("test.go:1: ARB_GAS " + json.dumps(row) for row in rows)


class ArbTest(unittest.TestCase):
    def setUp(self):
        self.rows = rows_for_tests()

    def test_shared_runner_pins_context_and_compiles_only_the_overlay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            node = root / "node"
            (node / "app").mkdir(parents=True)
            fixture = root / "fixture.go"
            runner = root / "runner.py"
            fixture.write_bytes(b"fixture")
            runner.write_bytes(b"runner")
            context = root / "context.json"
            context.write_text(json.dumps({"node": str(node), "version": "3.22.0",
                                           "source_commit": "a" * 40}))
            upstream = {"thornode": {"commit": "a" * 40},
                        "wasmd": {"version": "v0.54.12"},
                        "runtime": {"wasmvm": "v2.2.11"}}
            with patch.dict(os.environ, RUJIRA_SIM_COMPOSED_CONTEXT=str(context)):
                with patch.object(arb, "output", side_effect=["sim-head", "go version test"]):
                    meta = arb.run_metadata(node, upstream, "flags", "3.22.0",
                                            {"baseline": {}}, fixture, runner, suite="test")
            self.assertEqual("sim-head", meta["simulator"])
            self.assertEqual("a" * 40, meta["configured_profile"]["source_commit"])
            self.assertNotIn("node", meta["configured_profile"])
            self.assertEqual(arb.sha(fixture), meta["fixture_sha256"])
            self.assertEqual("test", meta["suite"])
            replacement = {str(node / "app/fixture_test.go"): str(fixture)}
            with patch.object(arb.subprocess, "run") as go:
                binary = arb.compile_fixture(node, root, "flags", "fixture.test", replacement)
            self.assertEqual(root / "fixture.test", binary)
            self.assertEqual(replacement, json.loads((root / "overlay.json").read_text())["Replace"])
            self.assertEqual(node, go.call_args.kwargs["cwd"])
            self.assertIn("-overlay", go.call_args.args[0])

    def test_complete_run(self):
        self.assertEqual(self.rows, arb.parse(log(self.rows)))
        report = arb.compare(self.rows, self.rows)
        self.assertEqual(29, len(self.rows))
        self.assertEqual(245, sum(len(row["jobs"]) for row in self.rows))
        self.assertEqual(2500, report["batch-20"]["baseline"]["total"])
        self.assertEqual(250, report["batch-20"]["baseline"]["peak_block"])
        self.assertIn("Diagnostic only", arb.render(report, "test", True))

    def test_reject_incomplete_duplicate_or_unknown_cases(self):
        for rows in ([], self.rows[:-1], self.rows + self.rows[-1:],
                     [dict(self.rows[0], case="unknown")] + self.rows[1:]):
            with self.assertRaises(ValueError):
                arb.parse(log(rows))

    def test_reject_wrong_gas_or_settlement(self):
        for broken in ({"job_limit": 19}, {"jobs": [100]}, {"scheduled_gas": 80},
                       {"total_gas": 160}, {"control_gas": 0}, {"queue_after": 1},
                       {"arb_delta": "0"}, {"lots": []}, {"delta_denom": "btc-btc"}):
            rows = copy.deepcopy(self.rows)
            rows[1].update(broken)
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                arb.parse(log(rows))

    def test_queue_draining_to_a_refund_does_not_count(self):
        next(row for row in self.rows if row["case"] == "queue-49")["trader"] = "50rune"
        with self.assertRaises(ValueError):
            arb.parse(log(self.rows))

    def test_changed_outcomes_and_changed_work_are_visible_separately(self):
        after = copy.deepcopy(self.rows)
        after[1].update(total_gas=165, native_gas=65)
        after[2].update(arb_delta="2")
        after[-1].update(control_gas=29)
        diff = arb.compare(self.rows, after)
        self.assertEqual(10, diff["small"]["change_pct"]["total"])
        self.assertEqual([], diff["small"]["changed_fields"])
        self.assertEqual(["arb_delta"], diff["reverse"]["changed_fields"])
        self.assertEqual(["control_gas"], diff["batch-20"]["changed_fields"])

    def test_wrong_artifact_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "contract").write_bytes(b"fixture")
            manifest = root / "inputs.json"
            manifest.write_text(json.dumps({"baseline": {"source": "212", "fin": {
                "path": "contract", "sha256": "0" * 64}}}))
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                arb.artifacts(manifest, root)

    def test_wrong_release_fails_before_preparing_node(self):
        with self.assertRaisesRegex(SystemExit, "No run started"):
            arb.verify_profile("wrong-version")

    def test_configured_profile_uses_the_composed_source_and_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            node = root / "thornode"
            (node / "app").mkdir(parents=True)
            context = root / "context.json"
            context.write_text(json.dumps({
                "node": str(node), "version": "3.22.0", "source_commit": "a" * 40,
                "hooks_commit": "b" * 40, "wasmd_version": "v0.54.12",
                "ldflags": "-X version=3.22.0", "build_tags": ["mainnet"],
            }))
            with patch.dict(os.environ, RUJIRA_SIM_COMPOSED_CONTEXT=str(context)):
                with self.assertRaisesRegex(SystemExit, "No run started"):
                    arb.verify_profile("3.21.0")
                with patch.object(arb, "output", side_effect=["a" * 40, "v2.2.9"]):
                    actual, source, flags = arb.verify_profile("3.22.0")
            self.assertEqual(node, actual)
            self.assertEqual("a" * 40, source["thornode"]["commit"])
            self.assertEqual("v0.54.12", source["wasmd"]["version"])
            self.assertEqual("-X version=3.22.0", flags)


if __name__ == "__main__":
    unittest.main()
