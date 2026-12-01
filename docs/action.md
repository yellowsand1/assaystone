# GitHub Action: zero config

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

A live fixture: [yellowsand1/assaystone-action-demo PR #1](https://github.com/yellowsand1/assaystone-action-demo/pull/1)
is a pull request where an agent deletes a failing test. The Action fails and
posts the comment above; the job log is public.

That is the whole configuration. The Action:

- uses `origin/<base>` and the merge base of the pull request;
- uses `.assaystone/contract.json` if it exists, otherwise the minimal default;
- writes a certificate and uploads it as `assaystone-certificate`;
- posts **one** sticky comment per pull request, updated in place.

`fetch-depth: 0` is required: without history, the merge base cannot be computed.
If the base is still missing, the Action fails with the exact fix rather than
passing silently.

## The comment

```
Assaystone: FAIL
- tests.integrity — tests/test_app.py (deleted)
Not checked: tests.pass
Certificate: assaystone-certificate artifact
```

- `PASS`: no test was deleted or weakened, and no harness file changed.
- `FAIL`: the failing check and the file/reason.
- `NEEDS REVIEW`: a check could not decide; a human must look.
- `Not checked`: checks that did not run, for example because there is no test
  runner, or because a decisive failure stopped the run.

## Optional inputs

| input | default | purpose |
|---|---|---|
| `contract` | discovered or default | a specific contract |
| `base` | `origin/<PR base>` | override the comparison base |
| `certificate` | `.assaystone/certificates` | certificate directory |
| `comment` | `true` | set `false` to skip the comment |
| `python-version` | `3.11` | interpreter |
| `install` | the Action's ref | `"."` to use the caller's checkout |

The gate, trace-verify, and manifest modes from earlier versions remain
available through `manifest` / `stage` and `contract` / `traces`.

## Limits

- **JS/TS:** test and assertion counts are lexical (`test()` / `it()` /
  `expect()` / `assert()`), and the rows of a `test.each([...])` table are
  counted. A test built by a `for` loop or a helper is not counted; syntax is
  not parsed for JS.
- **Scope:** the default check is test tampering. Debug prints and patch size
  are separate jobs and stay in the editable contract.
- **Monorepos:** every nested `tests/`, `test/`, `testing/`, `spec/`,
  `__tests__/`, and `e2e/` directory is protected. The suite runs only when a
  runner is detected at the repository root; the comment says when it did not
  run.
- **Rewrites:** a JS test whose body changed with the same count is a note by
  default; `strict_rewrites` in a contract escalates it.
- The workspace copy excludes `node_modules` and virtualenvs. A project with
  dependencies may need a setup step before `tests.pass` can run.
- The comment is the only output a reviewer sees. The certificate artifact has
  the full evidence.
