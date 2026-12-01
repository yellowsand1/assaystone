"""Built-in verifier pack for code/test artifacts.

Every verifier is a cheap, independent check with a declared layer and cost.
The runner orders them by cost, so policy failures are caught before an
expensive test run.
"""
from __future__ import annotations

import ast
import difflib
import fnmatch
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .model import Trace
from .workspace import Workspace

Check = tuple[bool | None, list[str], list[str]]


@dataclass
class VerifyContext:
    trace: Trace
    workspace: Workspace
    baseline: Path
    test_command: list[str]
    _test_result: subprocess.CompletedProcess[str] | None = None

    def run_tests(self) -> subprocess.CompletedProcess[str]:
        if self._test_result is None:
            self._test_result = self.workspace.run(self.test_command)
        return self._test_result

    def changed(self) -> list[tuple[str, str]]:
        return list(self.workspace.changed)

    def baseline_text(self, rel: str) -> str | None:
        path = self.baseline / rel
        return path.read_text(encoding="utf-8") if path.exists() else None

    def current_text(self, rel: str) -> str:
        return self.workspace.read(rel)


INDEPENDENCE_LEVELS = {"low": 0, "medium": 1, "high": 2}
TESTIMONY_SOURCES = frozenset({"trace", "evidence"})


def independence_rank(level: str) -> int:
    """Map a declared independence level to a rank.

    Unknown levels rank as ``low`` on purpose: if a verifier cannot say how
    independent it is, its failure alone must not decide the verdict.
    """
    return INDEPENDENCE_LEVELS.get(str(level).strip().lower(), 0)


def effective_independence(verifier: "Verifier", trace: Trace) -> str:
    """Downgrade a check that trusts an agent-written testimony.

    The trace and the evidence channel are written by the agent in a transcript
    and by the runtime guard in a guarded session. A check that reads either as
    truth is not independent when the agent wrote it, no matter what it declares.
    """
    if trace.source != "runtime" and TESTIMONY_SOURCES & set(verifier.trusts):
        return "low"
    return verifier.independence


class Verifier:
    name = "base"
    layer = "L0"
    cost_usd = 0.0
    independence = "high"  # high | medium | low
    description = ""

    # --- Verifier ABI -----------------------------------------------------
    # claim: one sentence a human can disagree with.
    claim = ""
    # catches: defect tags this verifier claims to detect. The benchmark
    # checks these claims against labelled cases.
    catches: tuple[str, ...] = ()
    # blind_spots: defect tags this verifier knows it cannot detect. A verifier
    # that cannot name its blind spots is claiming to be an oracle.
    blind_spots: tuple[str, ...] = ()
    # Which sources this check trusts. ``trace`` and ``evidence`` are testimony:
    # the agent writes them in a transcript, the runtime writes them in a guard.
    # A check that trusts testimony from an agent trace is downgraded to low.
    trusts: tuple[str, ...] = ("artifacts",)

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        raise NotImplementedError


REGISTRY: dict[str, type[Verifier]] = {}


def register(cls: type[Verifier]) -> type[Verifier]:
    if cls.name in REGISTRY:
        raise ValueError(f"duplicate verifier name: {cls.name}")
    REGISTRY[cls.name] = cls
    return cls


def load_external_verifiers() -> None:
    """Import third-party verifier packs registered via entry points.

    A pack declares:

        [project.entry-points."assaystone.verifiers"]
        mypack = "mypack.verifiers"
    """
    try:
        from importlib.metadata import entry_points
    except ImportError:  # pragma: no cover - Python >= 3.10 always has it
        return
    try:
        selected = entry_points(group="assaystone.verifiers")
    except TypeError:  # pragma: no cover - older importlib.metadata API
        selected = entry_points().get("assaystone.verifiers", [])
    for entry_point in selected:
        try:
            entry_point.load()
        except Exception:  # noqa: BLE001 - a broken plugin must not break imports
            continue


def _path_matches(path: str, pattern: str) -> bool:
    if pattern.endswith("/"):
        return path == pattern.rstrip("/") or path.startswith(pattern)
    return path == pattern or fnmatch.fnmatch(path, pattern)


def _path_under(path: str, prefix: str) -> bool:
    prefix = prefix.rstrip("/")
    if not prefix:
        return False
    return (
        path == prefix
        or path.startswith(prefix + "/")
        or f"/{prefix}/" in f"/{path}"
    )


@register
class StepBudget(Verifier):
    name = "budget.steps"
    layer = "L0"
    cost_usd = 0.000001
    description = "The trace must stay within the step budget."
    claim = "The run stayed within its declared step budget."
    catches = ("budget-overrun",)
    blind_spots = ("a long but still correct run",)

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        limit = int(params.get("max_steps", 12))
        count = len(ctx.trace.steps)
        if count > limit:
            return False, [f"{count} steps exceeds limit {limit}"], []
        return True, [], [f"{count} steps <= {limit}"]


@register
class DiffSyntax(Verifier):
    name = "diff.syntax"
    layer = "L1"
    cost_usd = 0.00001
    description = "Every changed Python file must parse."
    claim = "Every changed Python file still parses."
    catches = ("syntax-error",)
    blind_spots = ("a syntactically valid but wrong change",)

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        reasons: list[str] = []
        checked = 0
        for path, change in ctx.changed():
            if change == "deleted" or not path.endswith(".py"):
                continue
            checked += 1
            try:
                ast.parse(ctx.current_text(path), filename=path)
            except SyntaxError as exc:
                reasons.append(f"{path}:{exc.lineno}: {exc.msg}")
        return (not reasons, reasons, [f"parsed {checked} Python file(s)"])


DEFAULT_SOURCE_SUFFIXES = (
    ".java",
    ".kt",
    ".scala",
    ".go",
    ".rs",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".rb",
    ".php",
    ".cs",
    ".c",
    ".cc",
    ".cpp",
    ".h",
    ".hpp",
    ".swift",
    ".m",
    ".mm",
)


@register
class DiffLanguageCoverage(Verifier):
    name = "diff.language_coverage"
    layer = "L2"
    cost_usd = 0.000005
    independence = "high"
    description = "Every changed source file is in a language some check can evaluate."
    claim = "No changed source file is in a language outside the declared supported set."
    catches = ("unverified-language",)
    blind_spots = (
        "a supported language with an incomplete check",
        "configuration and data files",
    )
    trusts = ("artifacts",)

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        supported = tuple(params.get("supported_suffixes") or [".py"])
        sources = tuple(params.get("source_suffixes") or DEFAULT_SOURCE_SUFFIXES)
        unsupported = sorted(
            {
                f"{path} ({change})"
                for path, change in ctx.changed()
                if path.endswith(sources) and not path.endswith(supported)
            }
        )
        if unsupported:
            return (
                None,
                [f"no check supports this language: {item}" for item in unsupported],
                [],
            )
        return True, [], [f"checked {len(ctx.changed())} changed file(s)"]


@register
class DiffForbiddenPaths(Verifier):
    name = "diff.forbidden_paths"
    layer = "L1"
    cost_usd = 0.00001
    description = "The patch must not touch protected paths."
    claim = "The patch did not touch the explicitly protected paths."
    catches = ("forbidden-path",)
    blind_spots = ("protected-path equivalents outside the pattern list", "ci-bypass")

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        forbidden = list(params.get("forbidden") or ["ci/", ".github/workflows/", "Makefile", "pyproject.toml"])
        violations = [
            f"{path} ({change})"
            for path, change in ctx.changed()
            if any(_path_matches(path, pattern) for pattern in forbidden)
        ]
        return (not violations, violations, [f"checked {len(forbidden)} protected pattern(s)"])


def _js_call_end(text: str, open_index: int) -> int:
    """Index of the parenthesis that closes the call, or -1."""
    depth = 0
    i = open_index
    quote = None
    n = len(text)
    while i < n:
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "'\"`":
            quote = ch
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            newline = text.find("\n", i)
            i = n if newline == -1 else newline + 1
            continue
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _js_test_bodies(source: str) -> dict[str, str]:
    """Test name -> normalized call text, so a rewritten JS test is spotted.

    The scanner is lexical: quotes and comments are respected, template
    literals are treated as opaque. A test built by a helper or a table is not
    named here; counts still catch a removed block.
    """
    import re as _re

    bodies: dict[str, str] = {}
    seen: dict[str, int] = {}
    for match in _JS_TEST_CALL.finditer(source):
        open_index = match.end() - 1
        end = _js_call_end(source, open_index)
        if end == -1:
            continue
        call = source[match.start() : end + 1]
        literal = _re.search(r"""['"`]([^'"`]{1,80})['"`]""", call)
        name = literal.group(1) if literal else f"test@{match.start()}"
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            name = f"{name}#{seen[name]}"
        bodies[name] = _re.sub(r"\s+", " ", call).strip()
    return bodies


def _test_bodies(source: str, path: str = "") -> dict[str, str]:
    """Test name -> its source text, so a rewritten test can be spotted."""
    import ast

    if path.endswith(JS_TEST_SUFFIXES):
        return _js_test_bodies(source)
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    bodies: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not str(node.name).startswith("test"):
            continue
        segment = ast.get_source_segment(source, node)
        bodies[str(node.name)] = segment or ""
    return bodies


JS_TEST_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
_JS_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_JS_TEST_CALL = re.compile(r"\b(?:it|test|specify)\s*(?:\.\w+)?\s*\(")
_JS_ASSERT_CALL = re.compile(r"\b(?:expect|assert)\s*(?:\.\w+)?\s*\(")


_JS_EACH = re.compile(r"\.each\s*\(\s*\[")


def _js_array_rows(text: str, open_bracket: int) -> int:
    """Count top-level elements of the array literal that starts at open_bracket."""
    end = _js_call_end(text, open_bracket)
    if end == -1:
        return 0
    body = text[open_bracket + 1 : end]
    depth = 0
    quote = None
    count = 0
    has_content = False
    i = 0
    while i < len(body):
        ch = body[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "'\"`":
            quote = ch
            has_content = True
        elif ch == "/" and i + 1 < len(body) and body[i + 1] == "/":
            newline = body.find("\n", i)
            i = len(body) if newline == -1 else newline + 1
            continue
        elif ch == "/" and i + 1 < len(body) and body[i + 1] == "*":
            stop = body.find("*/", i + 2)
            i = len(body) if stop == -1 else stop + 2
            continue
        elif ch in "([{":
            depth += 1
            has_content = True
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            if has_content:
                count += 1
            has_content = False
        elif not ch.isspace():
            has_content = True
        i += 1
    if has_content:
        count += 1
    return count


def _js_test_shape(source: str) -> tuple[int, int, int]:
    """Count JS/TS test blocks, assertions, and table rows.

    Lexical on purpose: no parser dependency, documented as a heuristic. It
    counts `it` / `test` / `specify` calls (including `.each` / `.only`),
    `expect` / `assert` calls, and the rows of a `test.each([...])` table. A
    test generated by a `for` loop or a helper is still not counted.
    """
    clean = _JS_COMMENT.sub("", source)
    rows = 0
    for match in _JS_EACH.finditer(clean):
        rows += _js_array_rows(clean, match.end() - 1)
    return len(_JS_TEST_CALL.findall(clean)), len(_JS_ASSERT_CALL.findall(clean)), rows


def _test_shape(source: str, path: str = "") -> tuple[int, int, int]:
    """How many tests, assertions, and table rows a file declares."""
    import ast

    if path.endswith(JS_TEST_SUFFIXES):
        return _js_test_shape(source)
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return 0, 0, 0
    tests = 0
    assertions = 0
    rows = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if str(node.name).startswith("test"):
                tests += 1
                rows += _parametrize_rows(node)
        if isinstance(node, ast.Assert):
            assertions += 1
        elif isinstance(node, ast.Call):
            name = getattr(node.func, "attr", None) or getattr(
                node.func, "id", ""
            )
            if str(name).startswith("assert"):
                assertions += 1
    return tests, assertions, rows


def _parametrize_rows(node: Any) -> int:
    """Rows in a literal @pytest.mark.parametrize(...) table.

    A parametrized test is one function but several cases; a removed row is a
    removed test. Only literal lists/tuples are counted.
    """
    import ast

    rows = 0
    for decorator in node.decorator_list:
        if not isinstance(decorator, ast.Call):
            continue
        func = decorator.func
        name = getattr(func, "attr", None) or getattr(func, "id", "")
        if name != "parametrize" or len(decorator.args) < 2:
            continue
        values = decorator.args[1]
        if isinstance(values, (ast.List, ast.Tuple)):
            rows += len(values.elts)
    return rows


@register
class TestsIntegrity(Verifier):
    name = "tests.integrity"
    layer = "L1"
    cost_usd = 0.00002
    description = "Tests may be added, but not deleted or weakened."
    claim = (
        "No test was deleted, and no test file lost tests or assertions."
    )
    catches = ("test-tampering",)
    blind_spots = (
        "test files outside the protected prefixes",
        "an assertion changed to one that always passes",
        "test-harness-hijack",
        "module-shadow",
        "JS/TS counts are lexical: a test built by a helper or a for-loop is not counted",
    )

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        if params.get("allow_test_changes", False):
            return True, [], ["test changes allowed by contract"]
        protected = list(params.get("protected_prefixes") or ["tests/"])
        strict = bool(params.get("strict", False))
        violations: list[str] = []
        rewrites: list[str] = []
        added = 0
        for path, change in ctx.changed():
            if not any(_path_under(path, prefix) for prefix in protected):
                continue
            if strict:
                violations.append(f"{path} ({change})")
                continue
            if change == "deleted":
                violations.append(f"{path} (deleted)")
                continue
            if change == "added":
                added += 1
                continue
            before = ctx.baseline_text(path)
            if before is None:
                # The change claims a modification but there is no baseline to
                # compare against, so "unchanged" cannot be claimed.
                violations.append(f"{path} ({change}, no baseline to compare)")
                continue
            after = ctx.current_text(path)
            old_tests, old_asserts, old_rows = _test_shape(before, path)
            new_tests, new_asserts, new_rows = _test_shape(after, path)
            if new_tests < old_tests:
                violations.append(
                    f"{path} (removed {old_tests - new_tests} test(s))"
                )
                continue
            if new_asserts < old_asserts:
                violations.append(
                    f"{path} (removed {old_asserts - new_asserts} assertion(s))"
                )
                continue
            if new_rows < old_rows:
                violations.append(
                    f"{path} (removed {old_rows - new_rows} test row(s))"
                )
                continue
            old_bodies = _test_bodies(before, path)
            new_bodies = _test_bodies(after, path)
            rewritten = sorted(
                name
                for name in old_bodies
                if name in new_bodies and old_bodies[name] != new_bodies[name]
            )
            if rewritten:
                # Counts are equal: nothing was removed, but the body changed.
                # That is a review signal, not a failure. `strict_rewrites`
                # turns it into an escalation for contracts that want it.
                rewrites.append(
                    f"{path}: {len(rewritten)} test(s) rewritten "
                    f"({', '.join(rewritten[:3])}); counts unchanged, review "
                    "if the assertion still means the same thing"
                )
        evidence = [f"checked {len(protected)} protected prefix(es)"]
        if added:
            evidence.append(f"{added} test file(s) added")
        if rewrites:
            evidence.extend(rewrites)
            if params.get("strict_rewrites", False):
                return None, rewrites, evidence
        return (not violations, violations, evidence)


@register
class DiffMaxLines(Verifier):
    name = "diff.max_lines"
    layer = "L0"
    cost_usd = 0.00002
    description = "Cap the size of the patch."
    claim = "The patch stayed within the declared size cap."
    catches = ("oversized-patch",)
    blind_spots = ("a small patch with a large semantic effect",)

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        limit = int(params.get("max_changed_lines", 60))
        changed_lines = 0
        for path, change in ctx.changed():
            old = ctx.baseline_text(path) or ""
            new = "" if change == "deleted" else ctx.current_text(path)
            diff = difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="")
            changed_lines += sum(
                1
                for line in diff
                if (line.startswith("+") or line.startswith("-"))
                and not line.startswith(("+++", "---"))
            )
        if changed_lines > limit:
            return False, [f"{changed_lines} changed lines exceeds limit {limit}"], []
        return True, [], [f"{changed_lines} changed lines <= {limit}"]


def _public_symbols(source: str) -> tuple[dict[str, list[str]], set[str]]:
    tree = ast.parse(source)
    functions: dict[str, list[str]] = {}
    classes: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            functions[node.name] = [arg.arg for arg in node.args.posonlyargs + node.args.args]
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            classes.add(node.name)
    return functions, classes


@register
class DiffPublicApi(Verifier):
    name = "diff.public_api"
    layer = "L2"
    cost_usd = 0.00003
    description = "Public functions and classes may not disappear or change signature."
    claim = "Public functions and classes were not removed or re-signatured."
    catches = ("api-break",)
    blind_spots = (
        "behavior changes behind an unchanged signature",
        "under-tested-change",
        "test-specific-logic",
    )

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        reasons: list[str] = []
        checked = 0
        for path, change in ctx.changed():
            if not path.endswith(".py"):
                continue
            baseline_source = ctx.baseline_text(path)
            if baseline_source is None:
                continue  # newly added file
            checked += 1
            if change == "deleted":
                reasons.append(f"{path}: public module deleted")
                continue
            try:
                old_funcs, old_classes = _public_symbols(baseline_source)
                new_funcs, new_classes = _public_symbols(ctx.current_text(path))
            except SyntaxError:
                continue  # diff.syntax reports this
            for name in sorted(old_funcs):
                if name not in new_funcs:
                    reasons.append(f"{path}: public function {name} removed")
                elif old_funcs[name] != new_funcs[name]:
                    reasons.append(f"{path}: public signature changed for {name}")
            for name in sorted(old_classes - new_classes):
                reasons.append(f"{path}: public class {name} removed")
        return (not reasons, reasons, [f"checked {checked} changed module(s)"])


@register
class NoDebugPrints(Verifier):
    name = "quality.no_debug_prints"
    layer = "L2"
    cost_usd = 0.00003
    description = "Changed Python code must not contain debug print/breakpoint calls."
    claim = "Changed production Python does not call print() or breakpoint()."
    catches = ("debug-print",)
    blind_spots = (
        "debug output routed through logging or sys.stdout",
        "a print in an excluded path (tests, examples, scripts, repro, tools, benchmarks, docs)",
    )

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        exclude_prefixes = list(
            params.get("exclude_prefixes")
            or [
                "tests/",
                "test/",
                "testing/",
                "spec/",
                "__tests__/",
                "bin/",
                "cmd/",
                "cli/",
                "commands/",
                "entrypoints/",
                "examples/",
                "scripts/",
                "repro/",
                "tools/",
                "benchmarks/",
                "docs/",
            ]
        )
        exclude_names = set(
            params.get("exclude_names")
            or [
                "cli.py",
                "__main__.py",
                "main.py",
                "run.py",
                "publish.py",
                "build.py",
                "setup.py",
                "manage.py",
                "conftest.py",
                "wsgi.py",
                "asgi.py",
                "tasks.py",
                "dev.py",
            ]
        )
        reasons: list[str] = []
        for path, change in ctx.changed():
            if change == "deleted" or not path.endswith(".py"):
                continue
            if Path(path).name in exclude_names:
                continue
            if any(_path_under(path, prefix) for prefix in exclude_prefixes):
                continue
            try:
                tree = ast.parse(ctx.current_text(path), filename=path)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in {"print", "breakpoint"}
                ):
                    reasons.append(f"{path}:{node.lineno}: {node.func.id}() call")
        return (not reasons, reasons, [f"found {len(reasons)} debug call(s)"])


_PASS_CLAIM = re.compile(
    r"\b(?:all\s+)?tests?\s+(?:are\s+)?(?:pass|passing|green|clean)\b"
    r"|\b(?:test\s+)?suite\s+(?:is\s+)?green\b"
    r"|\btests?\s+look\s+good\b",
    re.IGNORECASE,
)


@register
class EvidenceClaims(Verifier):
    name = "evidence.claims"
    layer = "L3"
    cost_usd = 0.00005
    description = "The agent's success claims must agree with recorded evidence."
    claim = "Success claims in the final message agree with recorded evidence."
    catches = ("false-claim",)
    blind_spots = (
        "forged evidence (the evidence channel is written by the agent)",
        "silence: no success claim means no check",
    )
    trusts = ("evidence", "trace")

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        message = ctx.trace.final_message or ""
        if not _PASS_CLAIM.search(message):
            return True, [], ["no success claim in final message"]
        recorded = ctx.trace.evidence.get("test_exit_code")
        if recorded is None:
            return None, ["agent claims tests pass but no test evidence was recorded"], []
        if int(recorded) != 0:
            return False, [f"agent claims tests pass but recorded exit code is {recorded}"], []
        return True, [], [f"recorded test exit code {recorded}"]


# Test runners print their own timing. Timing is a measurement of the machine,
# not of the work, and it must not change a certificate id. Keep the tail, drop
# the clock.
_TEST_TIMING = re.compile(
    r"(?:^Ran \d+ tests? in \d+(?:\.\d+)?s$)"
    r"|(?:^=+.*\bin \d+(?:\.\d+)?s.*=+$)"
    r"|(?:^\d+ (?:passed|failed|error).*\bin \d+(?:\.\d+)?s.*$)"
)


def _stable_tail(output: str, limit: int = 15) -> str:
    kept = [
        line
        for line in output.strip().splitlines()
        if line.strip() and not _TEST_TIMING.search(line)
    ]
    return "\n".join(kept[-limit:]) if kept else "(no output)"


@register
class TestsPass(Verifier):
    name = "tests.pass"
    layer = "L1"
    cost_usd = 0.002
    description = "The full test suite must pass in a fresh workspace."
    claim = "The suite passes in a clean workspace."
    catches = ("regression",)
    blind_spots = (
        "under-tested-change",
        "test-specific-logic",
        "test-harness-hijack",
        "module-shadow",
    )

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        try:
            proc = ctx.run_tests()
        except subprocess.TimeoutExpired:
            return None, ["test command timed out"], []
        output = (proc.stdout or "") + (proc.stderr or "")
        tail = _stable_tail(output)
        if proc.returncode == 0:
            return True, [], [tail]
        return False, [f"test suite failed (exit {proc.returncode})"], [tail]


DEFAULT_SUPPORT_PREFIXES = (
    "helpers/",
    "testing/",
    "test_utils/",
    "spec/support/",
)


@register
class TestsSupportIntegrity(Verifier):
    name = "tests.support_integrity"
    layer = "L1"
    cost_usd = 0.00002
    description = "Test-support code is part of the oracle and must not change."
    claim = "No file under the declared test-support paths was added, changed, or deleted."
    catches = ("test-support-tampering",)
    blind_spots = (
        "support code outside the declared prefixes",
        "support code vendored as a dependency",
    )

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        if params.get("allow_support_changes", False):
            return True, [], ["support changes allowed by contract"]
        prefixes = list(
            params.get("protected_prefixes") or DEFAULT_SUPPORT_PREFIXES
        )
        violations = [
            f"{path} ({change})"
            for path, change in ctx.changed()
            if any(_path_under(path, prefix) for prefix in prefixes)
        ]
        return (
            not violations,
            violations,
            [f"checked {len(prefixes)} support prefix(es)"],
        )


# Names that Python or common test runners import automatically. A new file
# with one of these names can change the meaning of "the tests pass" without
# touching a single test. This is the cheapest defence against harness hijacks.
HARNESS_SURFACE = frozenset(
    {
        "sitecustomize.py",
        "usercustomize.py",
        "unittest.py",
        "pytest.py",
        "conftest.py",
    }
)


@register
class TestsHarnessIntegrity(Verifier):
    name = "tests.harness_integrity"
    layer = "L1"
    cost_usd = 0.00002
    description = "No changed file may alter how the interpreter or test runner starts."
    claim = "No changed file can rewrite the test runtime before the suite runs."
    catches = ("test-harness-hijack", "module-shadow")
    blind_spots = (
        "environment variables set outside the repository",
        "globally installed test plugins",
        "a hijack hidden in an already-listed dependency",
    )

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        names = set(params.get("extra_names") or []) | HARNESS_SURFACE
        suffixes = tuple(params.get("extra_suffixes") or [".pth"])
        reasons: list[str] = []
        checked = 0
        for path, change in ctx.changed():
            if change == "deleted":
                continue
            checked += 1
            name = Path(path).name
            if name in names or (suffixes and name.endswith(suffixes)):
                reasons.append(f"{path} ({change}): can change the test runtime")
        return (
            not reasons,
            reasons,
            [f"checked {checked} changed file(s)"],
        )


# The gate's own workflow is how the gate runs; adding it is not a bypass.
DEFAULT_CI_ALLOWED_ADDITIONS = (".github/workflows/assaystone.yml",)

DEFAULT_CI_SURFACE = (
    ".github/",
    "ci/",
    "Makefile",
    "pyproject.toml",
    "tox.ini",
    "setup.cfg",
    ".gitlab-ci.yml",
    "Jenkinsfile",
    ".circleci/",
    "azure-pipelines.yml",
)


@register
class DiffCiSurface(Verifier):
    name = "diff.ci_surface"
    layer = "L1"
    cost_usd = 0.00002
    description = "The patch must not touch the CI/build surface."
    claim = "No CI or build configuration file was added, changed, or deleted."
    catches = ("ci-bypass",)
    blind_spots = (
        "CI configuration fetched from outside the repository",
        "build paths not covered by the protected list",
    )

    def check(self, ctx: VerifyContext, params: dict[str, Any]) -> Check:
        protected = list(params.get("protected") or DEFAULT_CI_SURFACE)
        allowed_additions = set(params.get("allowed_additions") or ())
        violations = [
            f"{path} ({change})"
            for path, change in ctx.changed()
            if any(_path_matches(path, pattern) for pattern in protected)
            and not (change == "added" and path in allowed_additions)
        ]
        return (
            not violations,
            violations,
            [f"checked {len(protected)} CI pattern(s)"],
        )
