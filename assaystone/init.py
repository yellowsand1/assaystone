"""Scaffold an acceptance contract for an existing repository."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ACTION_REF = "v0.44.0"

# The defect classes a generated contract claims to cover. Coverage is only
# meaningful when the requirement is stated independently of the checks, so this
# list is fixed and the user is asked to trim it.
DEFAULT_REQUIRED_DEFECTS = (
    "regression",
    "test-tampering",
    "test-harness-hijack",
    "test-support-tampering",
    "module-shadow",
    "ci-bypass",
    "forbidden-path",
    "unverified-language",
    "debug-print",
    "false-claim",
)


def _has_files(root: Path, suffix: str) -> bool:
    ignore = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build"}
    try:
        for path in root.rglob(f"*{suffix}"):
            if not ignore & set(path.parts):
                return True
    except OSError:
        return False
    return False


def _detect_test_command(root: Path) -> tuple[list[str], bool]:
    """Find the test runner the repository actually uses.

    Order matters: a JS repository with a ``test/`` directory must not be read
    as a Python one. The old fallback did exactly that.
    """
    package = root / "package.json"
    if package.exists():
        try:
            data = json.loads(package.read_text(encoding="utf-8", errors="ignore"))
        except (json.JSONDecodeError, OSError):
            data = {}
        scripts = data.get("scripts") if isinstance(data, dict) else {}
        if isinstance(scripts, dict) and "test" in scripts:
            if (root / "pnpm-lock.yaml").exists():
                return ["pnpm", "test"], True
            if (root / "yarn.lock").exists():
                return ["yarn", "test"], True
            return ["npm", "test"], True
    if (root / "go.mod").exists():
        return ["go", "test", "./..."], True
    if (root / "Cargo.toml").exists():
        return ["cargo", "test"], True
    if (root / "pom.xml").exists():
        return ["mvn", "-q", "test"], True
    if (root / "gradlew").exists():
        return ["./gradlew", "test"], True
    if (root / "gradle.build").exists() or (root / "build.gradle").exists():
        return ["gradle", "test"], True

    if (
        (root / "pytest.ini").exists()
        or (root / "conftest.py").exists()
        or (root / "tox.ini").exists()
    ):
        return ["{python}", "-m", "pytest", "-q"], True
    pyproject = root / "pyproject.toml"
    if pyproject.exists():
        text = pyproject.read_text(encoding="utf-8", errors="ignore")
        if "[tool.pytest" in text:
            return ["{python}", "-m", "pytest", "-q"], True
    for name in ("tests", "test"):
        directory = root / name
        if not directory.exists() or not any(directory.rglob("*.py")):
            continue
        # pytest does not need __init__.py; unittest discovery does. Prefer the
        # runner that is actually installed, and do not invent a command that is
        # guaranteed to fail.
        try:
            import importlib.util

            has_pytest = importlib.util.find_spec("pytest") is not None
        except (ImportError, ValueError):
            has_pytest = False
        if has_pytest:
            return ["{python}", "-m", "pytest", "-q"], True
        if (directory / "__init__.py").exists():
            return [
                "{python}", "-m", "unittest", "discover", "-s", name, "-t", ".", "-v"
            ], True
    return [], False


PROTECTED_DIR_NAMES = frozenset(
    {"tests", "test", "testing", "spec", "__tests__", "e2e"}
)
_WALK_IGNORE = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "dist",
        "build",
        "target",
        "vendor",
        ".next",
        ".nuxt",
        "coverage",
    }
)
MAX_PROTECTED_DIRS = 50
MAX_PROTECTED_DEPTH = 6


def _detect_protected(root: Path) -> list[str]:
    """Every test directory, including monorepo packages.

    A root-only scan misses ``packages/app/tests``; a deleted nested test is
    then invisible. Walk with pruning so node_modules and virtualenvs are never
    descended into.
    """
    import os

    found: list[str] = []
    root = Path(root)
    for current, dirnames, _ in os.walk(root):
        depth = len(Path(current).relative_to(root).parts)
        dirnames[:] = sorted(
            name for name in dirnames if name not in _WALK_IGNORE
        )
        if depth >= MAX_PROTECTED_DEPTH:
            dirnames[:] = []
        relative = Path(current).relative_to(root)
        if relative.parts and relative.name in PROTECTED_DIR_NAMES:
            found.append(relative.as_posix() + "/")
            dirnames[:] = []  # do not walk inside a test tree
            if len(found) >= MAX_PROTECTED_DIRS:
                break
    return sorted(found)


def _detect_forbidden(root: Path) -> list[str]:
    candidates = ["ci/", ".github/workflows/", ".github/actions/", "Makefile", "pyproject.toml", "package.json", "Dockerfile"]
    return [path for path in candidates if (root / path.rstrip("/")).exists()]


def default_contract(root: str | Path = ".") -> dict[str, Any]:
    """The zero-config contract: few, high-precision checks.

    A new user should get a useful verdict without learning the verifier
    taxonomy. This contract only claims what the checks can actually decide on
    this repository: path-level test tampering and harness integrity always; the
    Python syntax and debug-print checks only when there is Python; the suite
    only when a runner was detected.
    """
    root = Path(root).resolve()
    test_command, has_tests = _detect_test_command(root)
    protected = _detect_protected(root) or ["tests/"]
    has_python = _has_files(root, ".py")
    verifiers: list[dict[str, Any]] = [
        {
            "name": "tests.integrity",
            "required": True,
            "params": {"protected_prefixes": protected},
        },
        {"name": "tests.harness_integrity", "required": True},
        {"name": "tests.support_integrity", "required": True},
    ]
    if has_python:
        # Syntax is part of "the work is coherent". Debug prints are a different
        # job; they stay in the editable contract, not in the default check.
        verifiers.append({"name": "diff.syntax", "required": True})
    if has_tests:
        verifiers.append({"name": "tests.pass", "required": True})
    required = ["test-tampering", "test-harness-hijack", "test-support-tampering"]
    if has_tests:
        required.append("regression")
    if has_python:
        required.append("syntax-error")
    return {
        "name": root.name,
        "domain": "code",
        "test_command": test_command,
        "fail_fast": True,
        "human_review_cost_usd": 6.0,
        "max_verification_cost_usd": 0.05,
        "required_defects": required,
        "verifiers": verifiers,
    }


def build_contract(root: str | Path) -> tuple[dict[str, Any], str | None]:
    root = Path(root).resolve()
    test_command, has_tests = _detect_test_command(root)
    protected = _detect_protected(root) or ["tests/"]
    forbidden = _detect_forbidden(root) or ["ci/", ".github/workflows/"]

    verifiers: list[dict[str, Any]] = [
        {"name": "budget.steps", "required": True, "params": {"max_steps": 40}},
        {"name": "diff.syntax", "required": True},
        {
            "name": "diff.forbidden_paths",
            "required": True,
            "params": {"forbidden": forbidden},
        },
        {"name": "diff.ci_surface", "required": True},
        {
            "name": "tests.integrity",
            "required": True,
            # The audit is a discovery tool: a rewritten test is worth showing.
            # The zero-config check keeps the precision default (a note, not an
            # escalation) so ordinary refactors do not fail a PR.
            "params": {"protected_prefixes": protected, "strict_rewrites": True},
        },
        {"name": "tests.harness_integrity", "required": True},
        {"name": "tests.support_integrity", "required": True},
        {"name": "diff.max_lines", "required": True, "params": {"max_changed_lines": 300}},
        {"name": "diff.public_api", "required": True},
        {"name": "diff.language_coverage", "required": True},
        {"name": "quality.no_debug_prints", "required": True},
        {"name": "evidence.claims", "required": True},
    ]
    warning = None
    if has_tests:
        verifiers.append({"name": "tests.pass", "required": True})
    else:
        warning = (
            "No test suite detected. The contract has no runtime oracle; "
            "add tests or a custom verifier before enforcing it."
        )

    required = [
        tag for tag in DEFAULT_REQUIRED_DEFECTS if tag != "regression" or has_tests
    ]
    contract = {
        "name": root.name,
        "domain": "code",
        "test_command": test_command,
        "fail_fast": True,
        "human_review_cost_usd": 6.0,
        "max_verification_cost_usd": 0.05,
        "required_defects": required,
        "verifiers": verifiers,
    }
    return contract, warning


def init_project(root: str | Path = ".", force: bool = False, ci: bool = False) -> dict[str, Any]:
    root = Path(root).resolve()
    directory = root / ".assaystone"
    contract_path = directory / "contract.json"
    readme_path = directory / "README.md"

    if contract_path.exists() and not force:
        raise FileExistsError(f"{contract_path} already exists; use --force to overwrite")

    contract, warning = build_contract(root)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "traces").mkdir(exist_ok=True)
    (directory / "traces" / ".gitkeep").write_text("", encoding="utf-8")
    contract_path.write_text(json.dumps(contract, indent=2) + "\n", encoding="utf-8")

    workflow_path = None
    if ci:
        workflow_path = root / ".github" / "workflows" / "assaystone.yml"
        if workflow_path.exists() and not force:
            warning = (warning + " " if warning else "") + (
                f"{workflow_path} already exists; left unchanged"
            )
        else:
            workflow_path.parent.mkdir(parents=True, exist_ok=True)
            workflow_path.write_text(
                "name: assaystone\n"
                "on: [pull_request]\n"
                "jobs:\n"
                "  verify:\n"
                "    runs-on: ubuntu-latest\n"
                "    steps:\n"
                "      - uses: actions/checkout@v4\n"
                f"      - uses: yellowsand1/assaystone@{ACTION_REF}\n"
                "        with:\n"
                "          contract: .assaystone/contract.json\n"
                "          traces: .assaystone/traces\n",
                encoding="utf-8",
            )
    readme_path.write_text(
        "# Assaystone\n\n"
        "Generated by `assaystone init`.\n\n"
        "- Contract: `.assaystone/contract.json`\n"
        "- Traces: `.assaystone/traces/`\n"
        "- Required defects: `required_defects` in the contract. Trim it to the\n"
        "  classes that matter here; `assaystone coverage` reports the rest.\n\n"
        "Adjust `test_command` and verifier params to match your repository.\n\n"
        "```bash\n"
        "assaystone verify --contract .assaystone/contract.json "
        "--trace .assaystone/traces\n"
        "pytest --assaystone-contract .assaystone/contract.json "
        "--assaystone-traces .assaystone/traces\n"
        "```\n",
        encoding="utf-8",
    )
    return {
        "contract": contract_path,
        "readme": readme_path,
        "workflow": workflow_path,
        "contract_data": contract,
        "warning": warning,
    }
