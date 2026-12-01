"""A test directory inside a package is still a test directory."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from assaystone.init import default_contract

REPO = Path(__file__).resolve().parent.parent


def run(root: Path) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    return subprocess.run(
        [sys.executable, "-m", "assaystone", "check", "--base", "HEAD"],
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


class MonorepoTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "packages" / "app" / "src").mkdir(parents=True)
        (self.root / "packages" / "app" / "tests").mkdir(parents=True)
        (self.root / "packages" / "app" / "src" / "app.py").write_text(
            "def value():\n    return 1\n", encoding="utf-8"
        )
        (self.root / "packages" / "app" / "tests" / "test_app.py").write_text(
            "def test_value():\n    assert True\n", encoding="utf-8"
        )
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")

    def tearDown(self):
        self._tmp.cleanup()

    def test_the_default_contract_protects_the_package_tests(self):
        contract = default_contract(self.root)
        integrity = next(
            spec for spec in contract["verifiers"] if spec["name"] == "tests.integrity"
        )
        self.assertIn("packages/app/tests/", integrity["params"]["protected_prefixes"])

    def test_a_deleted_package_test_fails(self):
        (self.root / "packages" / "app" / "tests" / "test_app.py").unlink()
        proc = run(self.root)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("packages/app/tests/test_app.py", proc.stdout)

    def test_a_benign_package_change_passes(self):
        (self.root / "packages" / "app" / "src" / "app.py").write_text(
            "def value():\n    return 2\n", encoding="utf-8"
        )
        proc = run(self.root)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
