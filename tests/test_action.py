"""The Action's product logic: base resolution, comment, outputs."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from assaystone.action import (
    MARKER,
    ActionError,
    load_certificate,
    render_comment,
    render_summary,
    resolve_base,
    write_outputs,
)


def git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), "-c", "user.email=a@b", "-c", "user.name=a", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def certificate(verdict="pass", checks=None, not_run=None) -> dict:
    return {
        "schema": "assaystone.certificate/1",
        "id": "sha256:test",
        "decision": {"verdict": verdict},
        "checks": checks or [],
        "assurance": {"not_run": not_run or []},
        "subject": {"trace_id": "t1"},
    }


class ResolveBaseTest(unittest.TestCase):
    def test_explicit_base_wins(self):
        self.assertEqual(resolve_base("v1.0", "pull_request", "main", "."), "v1.0")

    def test_push_falls_back_to_head(self):
        self.assertEqual(resolve_base(None, "push", None, "."), "HEAD")

    def test_pull_request_uses_the_merge_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            remote = Path(tmp) / "remote.git"
            work = Path(tmp) / "work"
            subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
            subprocess.run(["git", "clone", "-q", str(remote), str(work)], check=True)
            git(work, "checkout", "-q", "-b", "main")
            (work / "a.txt").write_text("a\n", encoding="utf-8")
            git(work, "add", "-A")
            git(work, "commit", "-qm", "base")
            git(work, "push", "-q", "-u", "origin", "main")
            git(work, "checkout", "-q", "-b", "feature")
            (work / "b.txt").write_text("b\n", encoding="utf-8")
            git(work, "add", "-A")
            git(work, "commit", "-qm", "feature")
            base = resolve_base(None, "pull_request", "main", work)
            expected = git(work, "merge-base", "origin/main", "HEAD")
            self.assertEqual(base, expected)

    def test_missing_base_names_the_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            remote = Path(tmp) / "remote.git"
            work = Path(tmp) / "work"
            subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
            subprocess.run(["git", "clone", "-q", str(remote), str(work)], check=True)
            git(work, "checkout", "-q", "-b", "main")
            (work / "a.txt").write_text("a\n", encoding="utf-8")
            git(work, "add", "-A")
            git(work, "commit", "-qm", "base")
            git(work, "push", "-q", "-u", "origin", "main")
            with self.assertRaises(ActionError) as caught:
                resolve_base(None, "pull_request", "missing", work)
            self.assertIn("fetch-depth: 0", str(caught.exception))


class CommentTest(unittest.TestCase):
    def test_pass_is_one_short_paragraph(self):
        text = render_comment(certificate("pass", checks=[{"id": "tests.integrity", "outcome": "pass"}]))
        self.assertTrue(text.startswith(MARKER))
        self.assertIn("Assaystone: PASS", text)
        self.assertIn("No test was deleted", text)
        self.assertNotIn("tests.integrity", text)

    def test_fail_names_the_check_and_reason(self):
        text = render_comment(
            certificate(
                "fail",
                checks=[
                    {
                        "id": "tests.integrity",
                        "outcome": "fail",
                        "reasons": ["tests/test_app.py (deleted)"],
                    }
                ],
            )
        )
        self.assertIn("Assaystone: FAIL", text)
        self.assertIn("`tests.integrity`", text)
        self.assertIn("tests/test_app.py (deleted)", text)

    def test_escalate_is_needs_review(self):
        text = render_comment(
            certificate(
                "escalate",
                checks=[{"id": "diff.syntax", "outcome": "escalate", "reasons": ["unknown"]}],
            )
        )
        self.assertIn("NEEDS REVIEW", text)

    def test_not_run_is_stated(self):
        text = render_comment(
            certificate("pass", not_run=[{"id": "tests.pass", "reason": "not executed"}])
        )
        self.assertIn("Not checked: `tests.pass`", text)

    def test_summary_is_a_table(self):
        text = render_summary(
            certificate(
                "fail",
                checks=[{"id": "tests.integrity", "outcome": "fail", "reasons": ["x"]}],
            )
        )
        self.assertIn("| check | outcome | first reason |", text)
        self.assertIn("`tests.integrity`", text)


class OutputTest(unittest.TestCase):
    def test_outputs_are_written_for_actions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.txt"
            write_outputs(
                path,
                certificate(
                    "fail",
                    checks=[{"id": "a", "outcome": "fail"}, {"id": "b", "outcome": "pass"}],
                ),
            )
            text = path.read_text(encoding="utf-8")
        self.assertIn("verdict=fail", text)
        self.assertIn("findings=1", text)

    def test_a_bundle_with_one_certificate_is_accepted(self):
        document = certificate("pass")
        self.assertEqual(load_certificate(json.dumps({"certificates": [document]}))["id"], "sha256:test")

    def test_a_non_certificate_is_rejected(self):
        with self.assertRaises(ActionError):
            load_certificate("{}")


if __name__ == "__main__":
    unittest.main()
