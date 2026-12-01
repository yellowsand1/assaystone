# Field note: ten real merged pull requests

**Date:** 2026-11-30
**Question:** does the default check fire on PRs that did not touch tests?
**Sample:** 10 merged PRs from 5 public Python repositories — Flask (2), Click
(2), HTTPX (2), Starlette (2), pytest (2). Each PR touches at least one test
file and one Python source file, and changes at most 40 files.
**Method:** the first two qualifying PRs per repository from the 30 most
recently updated. Not a random sample. The comparison is the PR's merge base
(three-dot), not the target branch head at PR creation; the first run used the
wrong base and counted 236 unrelated files as deletions.
**Contract:** the default checks minus `tests.pass` — the snapshots do not have
the repositories' dependencies installed, so the suite is not a fair oracle
offline. `tests.integrity`, `tests.harness_integrity`, `diff.syntax`, and
`quality.no_debug_prints`.

## Result after the fixes

| PR | verdict | finding |
|---|---|---|
| flask#6168 | pass | — |
| flask#6096 | pass | — |
| click#3920 | pass | — |
| click#3902 | **fail** | `tests/test_compat.py` removed 1 test |
| httpx#482 | pass | — |
| httpx#1 | **fail** | `tests/test_api.py` removed 3 tests |
| starlette#3783 | pass | — |
| starlette#3544 | pass | — |
| pytest#15454 | pass | — |
| pytest#15476 | pass | — |

**False alarms: 0/10** under the definition "a finding on a PR that did not
remove or weaken a test, and did not change a harness file". **Review rate:
2/10**, and both findings are accurate descriptions of the diff:

- click#3902 removed `test_truncate_visible` because the function under test
  (`_truncate_visible`) was removed in the same PR.
- httpx#1 replaced seven tests in `tests/test_api.py` with four broader ones
  and added a `conftest.py`; the file lost three named tests.

Neither is a defect in a merged PR. Both are exactly the question the reviewer
should answer: *why did the test count drop?*

## What the first run got wrong

The first run, against the same 10 PRs, produced 4 fails and 1 escalation.
Three sources were noise:

| source | example | fix |
|---|---|---|
| `diff.max_lines` (500) | Flask 504 lines, Click 521 lines | removed from the default check; patch size is a scope check, not test tampering |
| debug prints in test dirs | `pytest` `testing/test_junitxml.py:925 print()` | `testing/`, `test/`, `spec/`, `__tests__/` excluded |
| rewritten test bodies | Flask, Click: one test rewritten, counts equal | a note, not an escalation, in the default; `strict_rewrites` for the audit |

The rewrite change also improved recall: in click#3902 the old check returned at
the rewritten file before it reached the deleted test; now it reaches both.

## Timing

Wall time per PR, including tarball download, extraction, and building the
two-commit snapshot: 2–28 seconds. The deterministic check itself is a small
part of that; the slowest case is the largest repository (pytest).

## What this supports

- The default path does not fire on ordinary merged PRs that touch tests.
- When it fires on a test-count drop, the reason names the file and the count.
- Three real PRs exposed three concrete false-alarm sources; the fixes are in
  the default contract and the checks, not in a report.

## What it does not support

- Python only. The JavaScript sample did not yield qualifying PRs in this pass.
- Ten PRs, selected by recency and filtered by test changes; not a population.
- The suite was not run; `tests.pass` is excluded from this measurement.
- No PR in the sample was authored by a coding agent; these are human PRs.
- The sample is merged PRs, so the two findings are presumed legitimate. A
  defect rate needs agent-authored or rejected PRs.


## Agent-authored sample (Week 3)

Six merged PRs with a Claude or Codex co-author trailer, found through the
commit search API and filtered to those that touch both tests and source. Each
PR was reconstructed at its merge base and checked with the same default set
minus `tests.pass`.

Result: **6 pass, 0 findings.** No agent-authored PR in this sample deleted or
weakened a test. This is a null result, not a success claim; S7 stays open.

The first pass did produce one finding: a `print()` in `native_e2e/publish.py`,
an entry-point module for a CI harness. Debug prints are a different job from
test tampering, so `quality.no_debug_prints` left the default check. For
contracts that keep it, the exclusion list now also covers `bin/`, `cmd/`,
`cli/`, `commands/`, `entrypoints/`, and common entry-point names.

## JavaScript

The JavaScript sample did not yield qualifying merged PRs in the first pass, so
the JS path is covered by fixtures instead:

- a JS repository is detected as `npm test`, not `python -m unittest`;
- `tests.integrity` counts `test()` / `it()` / `specify()` blocks and
  `expect()` / `assert()` calls lexically, so a removed JS test is found even
  when the remaining suite stays green;
- the golden test asserts exactly that: `npm test` exits 0, and the check
  fails with `removed 1 test(s)`.
