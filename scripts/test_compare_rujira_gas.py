"""Regression checks for rejecting incomplete benchmark comparisons."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


COMPARE = Path(__file__).with_name("compare-rujira-gas.py")


class CompareGasTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.before = Path(self.temp.name) / "before"
        self.after = Path(self.temp.name) / "after"
        self.before.mkdir()
        self.after.mkdir()

    def write(self, directory, rows, *, commit="same-revision", cases="all"):
        (directory / "metadata.txt").write_text(
            f"simulator_commit={commit}\ngo_version=go test\nlegacy_locals=1\n"
            f"suite=ghost\ncases={cases}\n"
        )
        (directory / "all.log").write_text("".join(
            f'GHOST_GAS case={name} gas={gas}\n'
            f'GHOST_OUTCOME case={name} json={json.dumps(outcome)}\n'
            for name, (gas, outcome) in rows.items()
        ))

    def compare(self, *extra):
        return subprocess.run(
            [sys.executable, str(COMPARE), "ghost", str(self.before), str(self.after), *extra],
            capture_output=True, text=True, check=False,
        )

    def test_matching_cases_and_outcomes_pass(self):
        rows = {"vault-deposit-low": (100, {"balance": "10"})}
        self.write(self.before, rows)
        self.write(self.after, {"vault-deposit-low": (110, {"balance": "10"})})
        self.assertEqual(self.compare().returncode, 0)

    def test_missing_case_fails(self):
        self.write(self.before, {"vault-deposit-low": (100, {"balance": "10"})})
        self.write(self.after, {"vault-withdraw-low": (110, {"balance": "10"})})
        self.assertEqual(self.compare().returncode, 2)

    def test_mismatched_metadata_fails(self):
        rows = {"vault-deposit-low": (100, {"balance": "10"})}
        self.write(self.before, rows)
        self.write(self.after, rows, commit="different-revision")
        self.assertEqual(self.compare().returncode, 2)

    def test_changed_outcome_fails(self):
        self.write(self.before, {"vault-deposit-low": (100, {"balance": "10"})})
        self.write(self.after, {"vault-deposit-low": (100, {"balance": "9"})})
        self.assertEqual(self.compare().returncode, 2)

    def test_candidate_only_ghost_case_needs_explicit_exception(self):
        self.write(self.before, {"vault-deposit-low": (100, {"balance": "10"})})
        self.write(self.after, {
            "vault-deposit-low": (100, {"balance": "10"}),
            "credit-fin-check-64": (600, {"positions": 64}),
        })
        self.assertEqual(self.compare().returncode, 2)
        self.assertEqual(self.compare("--allow-candidate-only-fin-collateral").returncode, 0)


if __name__ == "__main__":
    unittest.main()
