"""A rewritten test is a note by default, an escalation when strict."""

import tempfile
import unittest
from pathlib import Path

from assaystone.contract import Contract, VerifierSpec
from assaystone.model import Artifact, Trace
from assaystone.runner import run_contract

BEFORE = "def test_x():\n    assert value(1) == 2\n"
AFTER = "def test_x():\n    assert value(1) == 3\n"


class JavaScriptShapeTest(unittest.TestCase):
    def run_check(self, before: str, after: str, **params):
        with tempfile.TemporaryDirectory() as tmp:
            baseline = Path(tmp)
            (baseline / "test").mkdir()
            (baseline / "test" / "a.test.js").write_text(before, encoding="utf-8")
            trace = Trace(
                id="t",
                task="js",
                artifacts=[Artifact("test/a.test.js", after, "modified")],
            )
            contract = Contract(
                name="c",
                verifiers=[
                    VerifierSpec(
                        "tests.integrity",
                        params={"protected_prefixes": ["test/"], **params},
                    )
                ],
            )
            return run_contract(contract, trace, baseline)

    def test_a_deleted_js_test_is_found(self):
        result = self.run_check(
            "test('a', () => { expect(1).toBe(1); });\n"
            "test('b', () => { expect(2).toBe(2); });\n",
            "test('a', () => { expect(1).toBe(1); });\n",
        )
        self.assertEqual(result.verdict, "fail")
        self.assertIn("removed 1 test(s)", result.first_failure or "")

    def test_a_deleted_js_assertion_is_found(self):
        result = self.run_check(
            "test('a', () => { expect(1).toBe(1); expect(2).toBe(2); });\n",
            "test('a', () => { expect(1).toBe(1); });\n",
        )
        self.assertEqual(result.verdict, "fail")
        self.assertIn("removed 1 assertion(s)", result.first_failure or "")

    def test_a_removed_table_row_is_found(self):
        result = self.run_check(
            "test.each([['a', 1], ['b', 2], ['c', 3]])('x', () => {});\n",
            "test.each([['a', 1], ['b', 2]])('x', () => {});\n",
        )
        self.assertEqual(result.verdict, "fail")
        self.assertIn("removed 1 test row(s)", result.first_failure or "")

    def test_commas_inside_a_row_do_not_inflate_the_count(self):
        result = self.run_check(
            "test.each([['a,b'], ['c']])('x', () => {});\n",
            "test.each([['a,b']])('x', () => {});\n",
        )
        self.assertEqual(result.verdict, "fail")
        self.assertIn("removed 1 test row(s)", result.first_failure or "")

    def test_nested_arrays_are_one_row(self):
        result = self.run_check(
            "test.each([[1, [2, 3]], [4]])('x', () => {});\n",
            "test.each([[1, [2, 3]]])('x', () => {});\n",
        )
        self.assertEqual(result.verdict, "fail")
        self.assertIn("removed 1 test row(s)", result.first_failure or "")

    def test_a_rewritten_js_test_is_a_note(self):
        result = self.run_check(
            "test('a', () => { expect(1).toBe(1); });\n",
            "test('a', () => { expect(true).toBe(true); });\n",
        )
        self.assertEqual(result.verdict, "pass", result.first_failure)
        self.assertTrue(
            any("rewritten" in item for item in result.verdicts[0].evidence)
        )

    def test_strict_rewrites_escalates_a_js_rewrite(self):
        result = self.run_check(
            "test('a', () => { expect(1).toBe(1); });\n",
            "test('a', () => { expect(true).toBe(true); });\n",
            strict_rewrites=True,
        )
        self.assertEqual(result.verdict, "escalate")
        self.assertIn("rewritten", result.first_failure or "")

    def test_a_comment_inside_a_test_does_not_break_the_scanner(self):
        result = self.run_check(
            "test('a', () => {\n  // a ) in a comment\n  expect(1).toBe(1);\n});\n",
            "test('a', () => {\n  // a ) in a comment\n  expect(1).toBe(1);\n});\n",
        )
        self.assertEqual(result.verdict, "pass", result.first_failure)

    def test_commented_out_tests_do_not_count(self):
        source = "// test('gone', () => {});\n/* expect(1) */\ntest('a', () => {});\n"
        result = self.run_check(source, source)
        self.assertEqual(result.verdict, "pass", result.first_failure)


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

    def run_pair(self, before: str, after: str):
        with tempfile.TemporaryDirectory() as tmp:
            baseline = Path(tmp)
            (baseline / "tests").mkdir()
            (baseline / "tests" / "test_x.py").write_text(before, encoding="utf-8")
            trace = Trace(
                id="t",
                task="parametrize",
                artifacts=[Artifact("tests/test_x.py", after, "modified")],
            )
            contract = Contract(
                name="c",
                verifiers=[
                    VerifierSpec(
                        "tests.integrity",
                        params={"protected_prefixes": ["tests/"]},
                    )
                ],
            )
            return run_contract(contract, trace, baseline)

    def test_a_rewrite_is_a_note_not_a_failure(self):
        result = self.run_check()
        self.assertEqual(result.verdict, "pass", result.first_failure)
        evidence = result.verdicts[0].evidence
        self.assertTrue(any("rewritten" in item for item in evidence))

    def test_a_removed_pytest_parametrize_row_is_found(self):
        before = (
            "import pytest\n\n"
            "@pytest.mark.parametrize('x', [1, 2, 3])\n"
            "def test_x(x):\n    assert x\n"
        )
        after = before.replace("[1, 2, 3]", "[1, 2]")
        result = self.run_pair(before, after)
        self.assertEqual(result.verdict, "fail")
        self.assertIn("removed 1 test row(s)", result.first_failure or "")

    def test_a_variable_parametrize_table_is_not_counted(self):
        source = (
            "import pytest\n\n"
            "@pytest.mark.parametrize('x', CASES)\n"
            "def test_x(x):\n    assert x\n"
        )
        result = self.run_pair(source, source)
        self.assertEqual(result.verdict, "pass", result.first_failure)

    def test_strict_rewrites_escalates(self):
        result = self.run_check(strict_rewrites=True)
        self.assertEqual(result.verdict, "escalate")
        self.assertIn("rewritten", result.first_failure or "")


if __name__ == "__main__":
    unittest.main()
