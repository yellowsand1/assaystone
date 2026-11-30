"""Run `assaystone check` for the composite Action and write its outputs.

Environment:
    ASSAYSTONE_BASE            explicit base ref (optional)
    ASSAYSTONE_CONTRACT        contract path (optional; default contract otherwise)
    ASSAYSTONE_CERT_DIR        where to write the certificate
    ASSAYSTONE_COMMENT_FILE    where to write the PR comment body
    GITHUB_STEP_SUMMARY        step summary file (optional)
    GITHUB_OUTPUT              action outputs file (optional)
    GITHUB_EVENT_NAME          pull_request or push
    GITHUB_BASE_REF            PR target branch
    GITHUB_REPOSITORY, GITHUB_RUN_ID, GITHUB_SERVER_URL   for the run link
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from assaystone.action import (  # noqa: E402
    ActionError,
    load_certificate,
    render_comment,
    render_summary,
    resolve_base,
    write_outputs,
    write_text,
)


def main() -> int:
    # Explicit root wins over the runner's global GITHUB_WORKSPACE, so the
    # script can be tested against a fixture without impersonating a runner.
    root = Path(
        os.environ.get("ASSAYSTONE_ROOT")
        or os.environ.get("GITHUB_WORKSPACE")
        or "."
    )
    base = resolve_base(
        os.environ.get("ASSAYSTONE_BASE") or None,
        os.environ.get("GITHUB_EVENT_NAME") or "",
        os.environ.get("GITHUB_BASE_REF") or None,
        root,
    )
    cert_dir = os.environ.get("ASSAYSTONE_CERT_DIR") or ".assaystone/certificates"
    comment_file = os.environ.get("ASSAYSTONE_COMMENT_FILE") or ".assaystone/comment.md"
    command = [
        sys.executable,
        "-m",
        "assaystone",
        "check",
        "--repo",
        str(root),
        "--base",
        base,
        "--json",
    ]
    contract = os.environ.get("ASSAYSTONE_CONTRACT") or ""
    if contract:
        command.extend(["--contract", contract])
    if cert_dir:
        command.extend(["--certificate", cert_dir])

    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode == 2 and "nothing to check" in proc.stderr.lower():
        document = {
            "decision": {"verdict": "pass"},
            "checks": [],
            "assurance": {"not_run": []},
        }
        comment = render_comment(document)
        comment = comment.replace(
            "No test was deleted or weakened, and no harness file changed (0 checks).",
            "No changes to check against the base ref.",
        )
        write_text(comment_file, comment)
        write_outputs(os.environ.get("GITHUB_OUTPUT"), document)
        return 0

    try:
        document = load_certificate(proc.stdout)
    except (ValueError, ActionError) as exc:
        message = (
            "## Assaystone: unable to check\n\n"
            f"`assaystone check` did not return a certificate: {exc}\n\n"
            "```\n" + (proc.stderr or proc.stdout)[-2000:] + "\n```\n"
        )
        write_text(comment_file, "<!-- assaystone:sticky -->\n" + message)
        return 2

    run_url = ""
    if os.environ.get("GITHUB_REPOSITORY") and os.environ.get("GITHUB_RUN_ID"):
        run_url = (
            f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/"
            f"{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        )
    comment = render_comment(document, run_url=run_url)
    write_text(comment_file, comment)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf-8") as handle:
            handle.write(render_summary(document))
    write_outputs(os.environ.get("GITHUB_OUTPUT"), document)
    return proc.returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ActionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
