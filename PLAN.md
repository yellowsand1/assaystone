# PLAN — Six weeks to a real answer

> Executes `SPEC.md`. One bet: test tampering in coding-agent PRs, zero config,
> in the PR. Go/no-go: **2027-01-11**.

## Week 1 (Dec 1–7): the Action is the product

- [x] Zero-config GitHub Action: base from the PR, default contract, sticky
      comment, certificate artifact.
- [x] Comment renderer with `FAIL` / `NEEDS REVIEW` / `PASS`, failing check,
      path, reason, `Not checked`.
- [x] Base resolution: `origin/<base>`, `merge-base`, loud failure on shallow
      clone with the exact fix.
- [x] `init` visible in `--help`; the default note points to a discoverable
      command.
- [x] Action integration test in CI: a fixture PR with a deleted test must fail
      and write a certificate.
- [x] Release 0.40 (and 0.40.1 for the install-path fix).
- [x] **Real PR proof:** `yellowsand1/assaystone-action-demo` PR #1 — the Action
      failed, posted the comment, and caught a packaging bug CI did not:
      `github.action_repository` was empty in the composite action.

## Week 2 (Dec 8–14): measure on real PRs

- [x] Collect 10 merged PRs from real Python/JS repositories (with permission,
      public repos).
- [x] Run the Action/check on each; record PASS/FAIL, false alarms, time.
- [x] Publish `docs/field-note-prs.md`: sample, method, numbers, limits.
- [x] External adoption is a metric, not an ask to the owner. Installation is one
      workflow; the evidence is public. The owner is not asked to recruit.
- [x] Fix only the false alarms the data shows; no new features.
- [x] **Result:** 8 pass, 2 accurate test-count findings, **0 false alarms**
      under the definition; review rate 2/10. Three noise sources removed:
      `diff.max_lines`, debug prints in test directories, and rewrite
      escalations. The demo PR reruns on 0.41.0 and updates one sticky comment.
- [ ] **Still open:** five external teams. This is the only Week 2 item that
      needs people, and it stays open until someone outside this repository
      installs the Action.

## Week 3 (Dec 15–21): the first real catch

- [x] Search agent-authored merged PRs (Claude/Codex co-author trailers); measure
      them with the same method.
- [x] **Result:** 6 agent-authored PRs, 6 pass, 0 findings. No real catch in this
      sample; S7 stays open.
- [x] Cut a default check that produced more noise than signal:
      `quality.no_debug_prints` is a different job and left the default.
- [x] JS/TS parity: `tests.integrity` counts `test()` / `it()` / `expect()` /
      `assert()` blocks, so a removed JS test is found with the suite still
      green; a golden test covers it.
- [ ] Continue the agent sample until a real catch, or until the sample is large
      enough to say it is rare.

## Week 4 (Dec 22–28): harden the narrow path

- [ ] Monorepo and shallow-clone handling; base refs other than `main`.
- [ ] JavaScript path-level parity; state clearly what is not checked.
- [ ] Comment UX: one screen, no jargon, one next action.
- [ ] Keep the deterministic layer under one second on a 200-file diff.

## Week 5 (Dec 29–Jan 4): external proof

- [ ] 3 external repositories running the Action on a real PR.
- [ ] One external issue/contract/spec authored by someone else.
- [ ] Measure false alarms on their PRs; publish the aggregate.
- [ ] No new features. Only fixes the external users ask for.

## Week 6 (Jan 5–11): decide

- [ ] Compile S1–S8 from `SPEC.md`.
- [ ] **Go:** the narrow job holds; only then re-introduce calibration / spec /
      transport as the trust layer, in docs, not the pitch.
- [ ] **No-go:** archive the platform (lab, plane, hooks beyond the check),
      keep `assaystone check` and the Action as a small standalone tool.
- [ ] Write the post-mortem either way: what was built, what was learned, what
      was deleted.

## Metrics

| metric | where | target |
|---|---|---|
| TTFV (install → verdict) | cold start | < 2 min |
| Action (add → comment) | CI | < 2 min |
| deterministic layer | 200-file diff | < 1 s |
| false alarms | 10 real PRs | < 5% |
| catch that tests missed | field note | ≥ 1 |
| external repos | GitHub | ≥ 3 |

## Rules for the six weeks

1. No release unless it improves a metric above or fixes a bug.
2. No new verifier, command, or schema.
3. Every change answers: which user, which job, which metric.
4. Specs, calibration, transport stay in the code and docs; they do not appear in
   the first-run output or the README opening.
5. If the week's work cannot be measured, it is not the week's work.

## Risks and mitigations

| risk | mitigation |
|---|---|
| Shallow clone breaks the base ref | fail with `fetch-depth: 0`; never pass silently |
| No runner in the workspace | state "suite not run"; do not invent a command |
| JS/Go/Java syntax not checked | path-level only; say it in the comment |
| Monorepos have several test roots | detect the nearest root; allow `--contract` |
| Comment spam | one sticky comment, updated by a hidden marker |
| False alarms kill trust | measure on 10 PRs before asking anyone to enforce |
| The team does not use GitHub | out of scope for this bet; do not build for it |
