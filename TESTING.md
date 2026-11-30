# Testing doctrine

The unit suite passed while the first run was broken. These rules exist so that
does not happen again.

## Test the user boundary, not the implementation

Every product change needs a test that starts where a user starts:

- a fresh git repository with **no `.assaystone/`**;
- no prepared contract, no bundled trace;
- one command: `python -m assaystone check`;
- a behavioral assertion: a benign change **passes**, a deleted test **fails**,
  an unsupported language **says so**.

`tests/test_golden_path.py` is the model. A feature that cannot be exercised
this way is not done.

## The fixture matrix

| fixture | must cover |
|---|---|
| Python repo with a workable runner | benign pass, deleted test fail, verbose output |
| Python repo without a runner | suite not run is stated |
| JavaScript repo | `npm test`, not `python -m unittest`; deleted test fail |
| no changes | explicit message, not a stack trace |
| no contract | the default contract is used and named |
| shallow clone / missing base | a loud error with the exact fix |

Add a fixture when a bug is found; the fixture is the regression test.

## Assertions are behavioral

- Do not assert internal names on the default path. `PASS` is the outcome;
  `tests.harness_integrity` is an implementation detail.
- Assert exit codes and the human sentence a user reads.
- Assert the negative: a benign change must not fail; a deleted test must not
  pass; an unsupported language must not be silent.

## The wheel is the product

The `package` job runs the built wheel in a clean venv against a fresh repo with
no config. If that step is red, the release is red, regardless of unit tests.

## The Action is a product surface

The composite Action gets its own integration test: a fixture PR with a deleted
test must fail and comment. The local CLI passing is not enough.

## Honesty about fixtures

- Self-authored fixtures are a floor, not a population. Mark them as such.
- External, redacted cases are worth more than ten synthetic ones.
- A test that only proves the code agrees with itself is not evidence of value.
