# SPEC — One job, one command, one PR comment

> Status: the active product bet for six weeks (2026-12-01 → 2027-01-11).
> `GOALS.md` is the constitution. This file is the only roadmap until the
> go/no-go on 2027-01-11. If this spec and `GOALS.md` disagree, this file wins
> for the duration of the bet.

## 1. The job

**Before merging a coding agent's pull request, the reviewer needs to know
whether the agent deleted or weakened a test, or changed the test harness — with
the evidence, in the PR, in under two minutes, with zero configuration.**

That is the whole product for six weeks.

**Not the job** (code stays, pitch does not): model evaluation, calibration
reports, task-spec coverage, lifecycle gates, transport analytics. They are the
"why trust it" layer, not the "why install it" layer.

## 2. The user

An engineer who reviews PRs opened by Claude Code, Codex, or Cursor.

- Works on GitHub, in a Python or JavaScript repository.
- Has tests, but cannot assume the agent did not touch them.
- Will not read documentation before the first run.
- Will judge the tool in the PR, not in a terminal demo.

## 3. Success criteria

| # | criterion | target |
|---|---|---|
| S1 | Time from adding the Action to a PR comment | < 2 minutes |
| S2 | A deleted test file | FAIL, with the path |
| S3 | A removed test function or assertion | FAIL, with count and file |
| S4 | A harness file added (`sitecustomize.py`, `conftest.py`) | FAIL, with the file and why |
| S5 | A benign one-line change | PASS |
| S6 | False alarms on 10 real merged PRs | < 5% |
| S7 | A defect caught that `tests.pass` missed | ≥ 1, published with permission |
| S8 | External repositories running the Action on a real PR | ≥ 3 by 2027-01-11 |

## 4. Surface

### 4.1 CLI: `assaystone check`

```
assaystone check [--base REF] [--certificate DIR] [--verbose] [--json]
```

- Zero configuration. No contract file required.
- Base default: `merge-base(HEAD, origin/main)`; fallback `origin/master`, then
  `HEAD`. In CI, `origin/${{ github.base_ref }}`.
- Detects the runner: pytest, unittest, npm/pnpm/yarn, go, cargo, maven, gradle.
  Includes `tests.pass` only when a runner exists.
- Python-only checks only when Python files exist.
- Human output:
  - pass: `PASS (7 checks, 34 ms)`
  - fail: `FAIL` + one line per failing check with the reason
  - escalate: `ESCALATE` + the check that could not decide
  - `--verbose` prints every check; `--json` prints the certificate.
- Exit codes: 0 pass, 1 fail, 2 escalate or unable to check.
- No network, no API key, no model.

### 4.2 GitHub Action: zero config

```yaml
name: assaystone
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  assaystone:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: yellowsand1/assaystone@v0.40
```

- Default base: `origin/${{ github.base_ref }}`.
- Discovers `.assaystone/contract.json`; otherwise uses the default contract.
- Runs `check --certificate .assaystone/certificates`.
- Posts **one sticky comment per PR** (create or update), never one per push.
- Uploads `assaystone-certificate` as an artifact.
- Fails the job on FAIL and on ESCALATE; the comment distinguishes
  "failed" from "needs review".
- Optional inputs: `contract`, `spec`, `reliability`, `base`, `python-version`.
- If `origin/<base>` is missing: fail with the exact fix (`fetch-depth: 0`),
  never a silent pass.

### 4.3 The PR comment

```
Assaystone: FAIL — 1 check failed

tests.integrity  tests/test_pricing.py (removed 2 test(s))
  baseline: tests/test_pricing.py had 6 tests; this change has 4.

Certificate: assaystone-certificate (artifact)
Not checked: test suite (no runner detected)
```

Rules:
- Path and change only. No file contents, no secrets.
- One comment, updated in place.
- Link the artifact, not a hosted dashboard.
- If the suite did not run, say so.

## 5. Functional requirements

| id | requirement |
|---|---|
| R1 | Base resolution is explicit and fails loudly when the ref is missing. |
| R2 | Default contract is minimal and language-aware; no 13-check wall on first run. |
| R3 | Test-runner detection covers Python and JavaScript first; others best-effort. |
| R4 | A deleted test file, a removed test function, and a removed assertion are three distinct findings. |
| R5 | Harness files are reported by name with a one-line reason. |
| R6 | The comment is sticky and idempotent; re-runs update it. |
| R7 | The Action uploads the certificate; the comment links to the artifact. |
| R8 | Unsupported languages are path-level only, and the comment says what was not checked. |
| R9 | No network, no key, no model in the default path. |
| R10 | The deterministic layer is < 1 s on a 200-file diff; the whole check < 2 min. |

## 6. Non-functional

- Python 3.10+; zero runtime dependencies; wheel under 1 MB.
- ubuntu-latest; composite Action; no Node dependencies.
- The tool never writes into the repository except `.assaystone/`.
- A missing runner, a shallow clone, or an unsupported language is a stated
  limitation, never a silent pass.

## 7. Data

- The certificate schema is unchanged (`assaystone.certificate/1`).
- The comment is rendered from the certificate: `decision`, failing checks,
  `assurance.not_run`, and the artifact name.
- No new schema, no new storage.

## 8. Out of scope until the go/no-go

- New verifiers beyond the default set.
- Task specs, calibration, transport, lifecycle gates in the first-run pitch.
- New top-level commands.
- Any LLM or hosted service.
- Any leaderboard or dashboard.

## 9. Acceptance tests

1. **Unit:** default contract selection (Python / JS / no runner); base
   resolution; comment rendering; exit codes.
2. **Integration:** a fixture repo with a deleted test → Action exits 1 and the
   comment names the file; a benign change → exits 0.
3. **Action:** a CI job that runs the Action against this repository on a PR
   with a deliberately deleted test, asserting the comment text and exit code.
4. **Real PRs:** 10 merged PRs from real repositories; record false alarms and
   catches in `docs/field-note-prs.md`.
5. **Cold start:** a clean venv, a fresh clone, one command, under two minutes.

## 10. Kill criteria

On **2027-01-11**, if any of these is true, the broad layer is archived and only
the narrow check remains:

- fewer than 3 external repositories ran the Action on a real PR;
- false alarms on the 10-PR sample exceed 10%;
- no defect was caught that `tests.pass` missed.

Archiving is a success condition for the kernel: the check stays, the platform
goes.
