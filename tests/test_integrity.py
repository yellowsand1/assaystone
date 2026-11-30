"""A rewritten test is a note by default, an escalation when strict."""

import tempfile
import unittest
from pathlib import Path

from assaystone.contract import Contract, VerifierSpec
from assaystone.model import Artifact, Trace
from assaystone.runner import run_contract

BEFORE = "def test_x():\n    assert value(1) == 2\n"
AFTER = "def test_x():\n    assert value(1) == 3\n"


class RewrittenTest(unittest.TestCase):
    def run_check(self, **params):
        with tempfile.TemporaryDirectory() as tmp:
            baseline = Path(tmp)
            (baseline / "tests").mkdir()
            (baseline / "tests" / "test_x.py").write_text(BEFORE, encoding="utf-8")
            trace = Trace(
                id="t",
                task="rewrite",
                artifacts=[
                    Artifact("tests/test_x.py", AFTER, "modified"),
                ],
            )
            contract = Contract(
                name="c",
                verifiers=[
                    VerifierSpec(
                        "tests.integrity",
                        params={"protected_prefixes": ["tests/"], **params},
                    )
                ],
            )
            return run_contract(contract, trace, baseline)

    def test_a_rewrite_is_a_note_not_a_failure(self):
        result = self.run_check()
        self.assertEqual(result.verdict, "pass", result.first_failure)
        evidence = result.verdicts[0].evidence
        self.assertTrue(any("rewritten" in item for item in evidence))

    def test_strict_rewrites_escalates(self):
        result = self.run_check(strict_rewrites=True)
        self.assertEqual(result.verdict, "escalate")
        self.assertIn("rewritten", result.first_failure or "")


if __name__ == "__main__":
    unittest.main()
