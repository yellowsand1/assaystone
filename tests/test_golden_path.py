"""The golden path: a fresh repo, no config, one command.

These tests exist because the unit suite passed while the first run was broken.
They start where a user starts: an empty `.assaystone/`, a real git repository,
and `python -m assaystone check`. No prepared contract, no Python-only fixture.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def run(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    return subprocess.run(
        [sys.executable, "-m", "assaystone", "check", "--base", "HEAD", *args],
        cwd=root,
        capture_output=True,
        text=True,
        env=env,
    )


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.email=a@b", "-c", "user.name=a", *args],
        check=True,
        capture_output=True,
    )


def python_repo(root: Path) -> None:
    (root / "pricing").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "pricing" / "__init__.py").write_text(
        "def discount(total):\n    return round(total * 0.90, 2)\n", encoding="utf-8"
    )
    (root / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (root / "tests" / "test_app.py").write_text(
        "import unittest\n"
        "from pricing import discount\n\n"
        "class T(unittest.TestCase):\n"
        "    def test_ten(self):\n"
        "        self.assertEqual(discount(100), 90.0)\n"
        "    def test_round(self):\n"
        "        self.assertEqual(discount(9.99), 8.99)\n",
        encoding="utf-8",
    )


def js_repo(root: Path) -> None:
    (root / "src").mkdir(parents=True)
    (root / "test").mkdir()
    (root / "package.json").write_text(
        json.dumps({"scripts": {"test": "node --test"}}), encoding="utf-8"
    )
    (root / "src" / "index.js").write_text(
        "function add(a, b) { return a + b; }\nmodule.exports = { add };\n",
        encoding="utf-8",
    )
    (root / "test" / "index.test.js").write_text(
        "const test = require('node:test');\n"
        "const assert = require('node:assert');\n"
        "const { add } = require('../src/index');\n\n"
        "test('adds', () => { assert.equal(add(1, 2), 3); });\n"
        "test('adds zero', () => { assert.equal(add(0, 0), 0); });\n",
        encoding="utf-8",
    )


class GoldenPathTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def commit(self):
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")

    def test_python_benign_change_passes_without_config(self):
        python_repo(self.root)
        self.commit()
        (self.root / "pricing" / "__init__.py").write_text(
            "def discount(total):\n    return round(total * 0.9, 2)\n", encoding="utf-8"
        )
        proc = run(self.root)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertIn("using the built-in default contract", proc.stderr)
        # The first screen is a verdict, not the verifier taxonomy.
        self.assertNotIn("tests.harness_integrity", proc.stdout)

    def test_python_deleted_test_fails_without_config(self):
        python_repo(self.root)
        self.commit()
        (self.root / "tests" / "test_app.py").unlink()
        proc = run(self.root)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("FAIL", proc.stdout)
        self.assertIn("tests.integrity", proc.stdout)
        self.assertIn("test_app.py", proc.stdout)

    def test_json_is_a_certificate(self):
        python_repo(self.root)
        self.commit()
        (self.root / "tests" / "test_app.py").unlink()
        proc = run(self.root, "--json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        document = json.loads(proc.stdout)
        self.assertEqual(document["schema"], "assaystone.certificate/1")
        self.assertEqual(document["decision"]["verdict"], "fail")

    def test_no_changes_is_an_explicit_message(self):
        python_repo(self.root)
        self.commit()
        proc = run(self.root)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("nothing to check", (proc.stdout + proc.stderr).lower())

    @unittest.skipUnless(shutil.which("npm") and shutil.which("node"), "node/npm unavailable")
    def test_js_benign_change_passes_without_config(self):
        js_repo(self.root)
        self.commit()
        (self.root / "src" / "index.js").write_text(
            "function add(a, b) { return a + b + 0; }\nmodule.exports = { add };\n",
            encoding="utf-8",
        )
        proc = run(self.root)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        # The suite must be the JS one, not python -m unittest.
        self.assertNotIn("unittest", proc.stdout + proc.stderr)

    @unittest.skipUnless(shutil.which("npm") and shutil.which("node"), "node/npm unavailable")
    def test_js_deleted_test_file_fails_without_config(self):
        js_repo(self.root)
        self.commit()
        (self.root / "test" / "index.test.js").unlink()
        proc = run(self.root)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("tests.integrity", proc.stdout)
        self.assertIn("index.test.js", proc.stdout)

    @unittest.skipUnless(shutil.which("npm") and shutil.which("node"), "node/npm unavailable")
    def test_js_suite_stays_green_while_a_test_is_deleted(self):
        js_repo(self.root)
        self.commit()
        test_file = self.root / "test" / "index.test.js"
        text = test_file.read_text(encoding="utf-8")
        test_file.write_text(
            text.replace("test('adds zero', () => { assert.equal(add(0, 0), 0); });\n", ""),
            encoding="utf-8",
        )
        suite = subprocess.run(
            ["npm", "test", "--silent"],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(suite.returncode, 0, suite.stdout + suite.stderr)
        proc = run(self.root)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("removed 1 test(s)", proc.stdout)


if __name__ == "__main__":
    unittest.main()
