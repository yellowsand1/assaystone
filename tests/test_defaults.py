"""The zero-config path: one command, no taxonomy, no contract file."""

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from assaystone import cli
from assaystone.init import default_contract


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.email=a@b", "-c", "user.name=a", *args],
        check=True,
        capture_output=True,
    )


class DefaultContractTest(unittest.TestCase):
    def test_a_js_repo_uses_npm_test_and_no_python_syntax(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"scripts": {"test": "node test/index.js"}}), encoding="utf-8"
            )
            (root / "test").mkdir()
            (root / "test" / "index.test.js").write_text("", encoding="utf-8")
            contract = default_contract(root)
        names = {spec["name"] for spec in contract["verifiers"]}
        self.assertEqual(contract["test_command"], ["npm", "test"])
        self.assertIn("tests.pass", names)
        self.assertIn("tests.integrity", names)
        self.assertNotIn("diff.syntax", names)

    def test_a_python_repo_uses_python_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tests").mkdir()
            (root / "tests" / "test_x.py").write_text("", encoding="utf-8")
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            contract = default_contract(root)
        names = {spec["name"] for spec in contract["verifiers"]}
        self.assertIn("diff.syntax", names)
        self.assertIn("tests.pass", names)
        self.assertNotIn("quality.no_debug_prints", names)

    def test_a_repo_without_tests_omits_the_suite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            contract = default_contract(root)
        names = {spec["name"] for spec in contract["verifiers"]}
        self.assertNotIn("tests.pass", names)
        self.assertIn("tests.integrity", names)

    def test_a_python_test_dir_without_a_runner_omits_the_suite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tests").mkdir()
            (root / "tests" / "test_x.py").write_text("def test_x(): pass\n", encoding="utf-8")
            from unittest.mock import patch

            with patch("importlib.util.find_spec", return_value=None):
                contract = default_contract(root)
        names = {spec["name"] for spec in contract["verifiers"]}
        # unittest discovery cannot import this directory; pytest may not be
        # installed. Do not invent a command that is guaranteed to fail.
        self.assertNotIn("tests.pass", names)


class ZeroConfigCheckTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "pricing").mkdir()
        (self.root / "tests").mkdir()
        (self.root / "pricing" / "app.py").write_text(
            "def f():\n    return 1\n", encoding="utf-8"
        )
        (self.root / "tests" / "test_app.py").write_text(
            "def test_x():\n    assert True\n", encoding="utf-8"
        )
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")

    def tearDown(self):
        self._tmp.cleanup()

    def test_no_contract_still_produces_a_verdict(self):
        (self.root / "tests" / "test_app.py").unlink()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(
                ["check", "--repo", str(self.root), "--base", "HEAD", "--json"]
            )
        self.assertEqual(code, 1)
        document = json.loads(out.getvalue())
        self.assertEqual(document["decision"]["verdict"], "fail")
        self.assertIn(
            "tests.integrity", {check["id"] for check in document["checks"]}
        )
        self.assertEqual(document["contract"]["name"], self.root.name)

    def test_a_clean_change_passes_with_the_summary(self):
        (self.root / "pricing" / "app.py").write_text(
            "def f():\n    return 2\n", encoding="utf-8"
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["check", "--repo", str(self.root), "--base", "HEAD"])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("PASS", text)
        self.assertIn("checks", text)
        self.assertNotIn("tests.harness_integrity", text)


if __name__ == "__main__":
    unittest.main()
