"""End to end through the Action's run script, not just its functions."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "action_check.py"


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.email=a@b", "-c", "user.name=a", *args],
        check=True,
        capture_output=True,
    )


class ActionScriptTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "repo"
        (self.root / "pricing").mkdir(parents=True)
        (self.root / "tests").mkdir()
        (self.root / "pricing" / "__init__.py").write_text(
            "def f():\n    return 1\n", encoding="utf-8"
        )
        (self.root / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "tests" / "test_app.py").write_text(
            "import unittest\n\nclass T(unittest.TestCase):\n"
            "    def test_x(self):\n        self.assertTrue(True)\n",
            encoding="utf-8",
        )
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        self.comment = Path(self._tmp.name) / "comment.md"
        self.certs = Path(self._tmp.name) / "certs"

    def tearDown(self):
        self._tmp.cleanup()

    def run_script(self) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env.update(
            {
                "PYTHONPATH": str(REPO),
                "ASSAYSTONE_ROOT": str(self.root),
                "ASSAYSTONE_BASE": "HEAD",
                "ASSAYSTONE_CERT_DIR": str(self.certs),
                "ASSAYSTONE_COMMENT_FILE": str(self.comment),
                "GITHUB_EVENT_NAME": "push",
            }
        )
        return subprocess.run(
            [sys.executable, str(SCRIPT)],
            cwd=self.root,
            capture_output=True,
            text=True,
            env=env,
        )

    def test_a_deleted_test_fails_and_writes_the_comment(self):
        (self.root / "tests" / "test_app.py").unlink()
        proc = self.run_script()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        text = self.comment.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("<!-- assaystone:sticky -->"))
        self.assertIn("Assaystone: FAIL", text)
        self.assertIn("tests.integrity", text)
        self.assertEqual(len(list(self.certs.glob("*.certificate.json"))), 1)

    def test_a_benign_change_passes(self):
        (self.root / "pricing" / "__init__.py").write_text(
            "def f():\n    return 2\n", encoding="utf-8"
        )
        proc = self.run_script()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Assaystone: PASS", self.comment.read_text(encoding="utf-8"))

    def test_no_changes_is_not_a_failure(self):
        proc = self.run_script()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("No changes to check", self.comment.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
