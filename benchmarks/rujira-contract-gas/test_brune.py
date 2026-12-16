import json
import unittest

import brune


def log(*, omit=None, duplicate=None, native=True):
    lines = []
    for case in brune.CASES:
        if case == omit:
            continue
        lines.append(f"BRUNE_GAS case={case} nodes=1 gas=100 max_gas=100 transactions=1")
        lines.append(f"BRUNE_OUTCOME case={case} json={json.dumps({'minted': '1'})}")
        if case == duplicate:
            lines.append(lines[-2])
        if native and case == "sell-after-native-leave-refund":
            lines.append(f"BRUNE_NATIVE case={case} leave_gas=20 returned_rune=10")
    return "\n".join(lines)


class BruneTest(unittest.TestCase):
    def test_comparison_requires_the_same_fin_wasm(self):
        manifest = {"baseline": {"fin": {"sha256": "a" * 64}},
                    "candidate": {"fin": {"sha256": "a" * 64}}}
        brune.require_same_fin(manifest)
        manifest["candidate"]["fin"]["sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "identical supporting FIN"):
            brune.require_same_fin(manifest)

    def test_complete_run_preserves_native_and_economic_evidence(self):
        rows = brune.parse(log())
        self.assertEqual(list(rows), list(brune.CASES))
        self.assertEqual(rows["sell-after-native-leave-refund"]["native"]["returned_rune"], 10)
        self.assertEqual(rows["maker-not-selected-32-same-block"]["outcome"]["minted"], "1")

    def test_missing_duplicate_or_unmeasured_refund_fails(self):
        for sample in (
            log(omit="revenue-after-quiet-period"),
            log(duplicate="maker-not-selected-32-same-block"),
            log(native=False),
            log().replace("leave_gas=20", "leave_gas=0"),
        ):
            with self.subTest(sample=sample[-100:]), self.assertRaises(ValueError):
                brune.parse(sample)


if __name__ == "__main__":
    unittest.main()
