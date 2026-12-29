"""Anti-padding AST checks: zero-assertion, mock-ratio over-mocking, cov names (`BL-19`)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from eng_guardrails.stacks.python.lint_tests_lib.e2e_hygiene import (
    E2E_COMMENT_LINE_RE as E2E_COMMENT_LINE_RE,
)
from eng_guardrails.stacks.python.lint_tests_lib.e2e_hygiene import (
    E2E_DOT_ONLY_RE as E2E_DOT_ONLY_RE,
)
from eng_guardrails.stacks.python.lint_tests_lib.e2e_hygiene import (
    E2E_SKIP_OR_FIXME_RE as E2E_SKIP_OR_FIXME_RE,
)
from eng_guardrails.stacks.python.lint_tests_lib.e2e_hygiene import (
    E2E_TRACKING_REF_RE as E2E_TRACKING_REF_RE,
)
from eng_guardrails.stacks.python.lint_tests_lib.e2e_hygiene import (
    E2E_WAIT_TIMEOUT_RE as E2E_WAIT_TIMEOUT_RE,
)
from eng_guardrails.stacks.python.lint_tests_lib.e2e_hygiene import (
    check_e2e_hygiene as check_e2e_hygiene,
)
from eng_guardrails.stacks.python.lint_tests_lib.e2e_hygiene import (
    check_e2e_untracked_skips as check_e2e_untracked_skips,
)
from eng_guardrails.stacks.python.lint_tests_lib.e2e_hygiene import (
    find_e2e_hygiene_violations as find_e2e_hygiene_violations,
)
from eng_guardrails.stacks.python.lint_tests_lib.e2e_hygiene import (
    find_e2e_untracked_skip_files as find_e2e_untracked_skip_files,
)
from eng_guardrails.stacks.python.lint_tests_lib.fast_suite_app import parse_python_ast_cached
from eng_guardrails.stacks.python.lint_tests_lib.no_throw_marker import (
    ALLOWED_NO_THROW_CATEGORIES as ALLOWED_NO_THROW_CATEGORIES,
)
from eng_guardrails.stacks.python.lint_tests_lib.no_throw_marker import (
    check_invalid_no_throw_invariant_markers as check_invalid_no_throw_invariant_markers,
)
from eng_guardrails.stacks.python.lint_tests_lib.no_throw_marker import (
    find_invalid_no_throw_invariant_markers as find_invalid_no_throw_invariant_markers,
)
from eng_guardrails.stacks.python.lint_tests_lib.no_throw_marker import (
    inspect_no_throw_invariant_marker,
)

DEFAULT_MIN_MOCKS = 3
DEFAULT_MOCK_RATIO = 2.0
MIN_TAUTOLOGICAL_MOCKS = 3
MOCK_CLASS_NAMES: frozenset[str] = frozenset(
    {"Mock", "MagicMock", "AsyncMock", "PropertyMock", "patch"}
)
TAUTOLOGICAL_MOCK_CREATORS: frozenset[str] = MOCK_CLASS_NAMES | frozenset(
    {"NonCallableMock", "create_autospec"}
)
MOCK_ASSERT_METHODS: frozenset[str] = frozenset(
    {
        "assert_called",
        "assert_called_once",
        "assert_called_with",
        "assert_called_once_with",
        "assert_any_call",
        "assert_has_calls",
        "assert_not_called",
        "assert_awaited",
        "assert_awaited_once",
        "assert_awaited_with",
        "assert_awaited_once_with",
        "assert_any_await",
        "assert_has_awaits",
        "assert_not_awaited",
    }
)
MOCK_ATTR_PROBES: frozenset[str] = frozenset(
    {"call_count", "called", "await_count", "call_args", "call_args_list"}
)
ASSERT_CALL_NAMES: frozenset[str] = frozenset({"raises", "warns", "fail", "xfail"})
COV_PADDING_FILE_RE = re.compile(
    r"(?:^test_.+_(?:cov|coverage)\.py$"
    r"|_(?:cov|coverage)_(?:padding|boost|suite|branches|fill)(?:_|\.py$)"
    r"|_extra_(?:cov|coverage)(?:_|\.py$))",
    re.IGNORECASE,
)
COV_PADDING_FUNC_RE = re.compile(r"(?:for_\d+_coverage|for_coverage|coverage_branches)")


def _iter_python_test_files(repo_root: Path) -> list[Path]:
    tests_dir = repo_root / "tests"
    if not tests_dir.is_dir():
        return []
    files: list[Path] = []
    for path in sorted(tests_dir.rglob("*.py")):
        if "__pycache__" in path.parts or "fakes" in path.parts:
            continue
        if path.name.startswith("test_"):
            files.append(path)
    return files


def is_pytest_fixture(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Return True if `node` is decorated as a pytest fixture."""
    for dec in node.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        if isinstance(target, ast.Name) and target.id == "fixture":
            return True
        if isinstance(target, ast.Attribute) and target.attr == "fixture":
            return True
    return False


def _has_direct_assertion(node: ast.AST) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Assert):
            return True
        if not isinstance(sub, ast.Call):
            continue
        func = sub.func
        is_name_assert = isinstance(func, ast.Name) and (
            func.id in ASSERT_CALL_NAMES or func.id.startswith(("assert", "_assert"))
        )
        is_attr_assert = isinstance(func, ast.Attribute) and (
            func.attr in ASSERT_CALL_NAMES or func.attr.startswith("assert")
        )
        if is_name_assert or is_attr_assert:
            return True
    return False


def _called_local_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
            names.add(sub.func.id)
    return names


def _is_mock_attr_call(func: ast.Attribute) -> bool:
    is_patch_target = func.attr in {"object", "dict"} and (
        (isinstance(func.value, ast.Name) and func.value.id == "patch")
        or (isinstance(func.value, ast.Attribute) and func.value.attr == "patch")
    )
    is_monkeypatch_setattr = (
        func.attr == "setattr"
        and isinstance(func.value, ast.Name)
        and func.value.id == "monkeypatch"
    )
    return func.attr in MOCK_CLASS_NAMES or is_patch_target or is_monkeypatch_setattr


def _count_mock_setups(node: ast.AST) -> int:
    count = 0
    for sub in ast.walk(node):
        if not isinstance(sub, ast.Call):
            continue
        func = sub.func
        is_mock_name = isinstance(func, ast.Name) and func.id in MOCK_CLASS_NAMES
        is_mock_attr = isinstance(func, ast.Attribute) and _is_mock_attr_call(func)
        if is_mock_name or is_mock_attr:
            count += 1
    return count


def _iter_test_functions(
    tree: ast.Module,
) -> tuple[
    list[ast.FunctionDef | ast.AsyncFunctionDef],
    dict[str, ast.FunctionDef | ast.AsyncFunctionDef],
]:
    tests: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    local_helpers: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            local_helpers[node.name] = node
            if node.name.startswith("test_") and not is_pytest_fixture(node):
                tests.append(node)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for item in node.body:
                if (
                    isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and item.name.startswith("test_")
                    and not is_pytest_fixture(item)
                ):
                    tests.append(item)
    return tests, local_helpers


def find_no_assertion_tests(repo_root: Path) -> list[str]:
    """Return sorted `<rel>::<test_fn>` lacking assertions directly or via 1-hop local helpers."""
    flagged: list[str] = []
    for path in _iter_python_test_files(repo_root):
        tree = parse_python_ast_cached(path)
        if tree is None:
            continue
        rel = path.relative_to(repo_root).as_posix()
        tests, helpers = _iter_test_functions(tree)
        for fn in tests:
            is_valid_no_throw, _ = inspect_no_throw_invariant_marker(fn)
            if is_valid_no_throw:
                continue
            if _has_direct_assertion(fn):
                continue
            called = _called_local_names(fn)
            if any(h in helpers and _has_direct_assertion(helpers[h]) for h in called):
                continue
            flagged.append(f"{rel}::{fn.name}")
    return sorted(set(flagged))


def find_over_mocked_tests(
    repo_root: Path,
    *,
    min_mocks: int = DEFAULT_MIN_MOCKS,
    mock_ratio: float = DEFAULT_MOCK_RATIO,
) -> list[str]:
    """Return `<rel>::<test_fn>` matching `audit_tests.py` mock-ratio over-mocking rules."""
    flagged: list[str] = []
    for path in _iter_python_test_files(repo_root):
        tree = parse_python_ast_cached(path)
        if tree is None:
            continue
        rel = path.relative_to(repo_root).as_posix()
        tests, helpers = _iter_test_functions(tree)
        for fn in tests:
            setups, real_asserts, _weak, _mock_asserts = count_test_assertion_signals(fn, helpers)
            if setups >= min_mocks and (real_asserts == 0 or (setups / real_asserts) >= mock_ratio):
                flagged.append(f"{rel}::{fn.name}")
    return sorted(set(flagged))


def find_coverage_padding_entries(repo_root: Path) -> list[str]:
    """Return sorted coverage-padding filenames and padding-named test IDs."""
    flagged: list[str] = []
    for path in _iter_python_test_files(repo_root):
        rel = path.relative_to(repo_root).as_posix()
        if COV_PADDING_FILE_RE.search(path.name):
            flagged.append(rel)
        tree = parse_python_ast_cached(path)
        if tree is None:
            continue
        tests, _ = _iter_test_functions(tree)
        for fn in tests:
            if COV_PADDING_FUNC_RE.search(fn.name):
                flagged.append(f"{rel}::{fn.name}")
    return sorted(set(flagged))


def check_no_assertion_tests(repo_root: Path, allowlist: set[str]) -> list[str]:
    """Fail on any zero-assertion Python test beyond `allowlist`."""
    return [entry for entry in find_no_assertion_tests(repo_root) if entry not in allowlist]


def check_over_mocked_tests(
    repo_root: Path,
    allowlist: set[str],
    *,
    min_mocks: int = DEFAULT_MIN_MOCKS,
    mock_ratio: float = DEFAULT_MOCK_RATIO,
) -> list[str]:
    """Fail on any Python test violating mock-ratio threshold beyond `allowlist`."""
    return [
        entry
        for entry in find_over_mocked_tests(repo_root, min_mocks=min_mocks, mock_ratio=mock_ratio)
        if entry not in allowlist
    ]


def check_coverage_padding_entries(repo_root: Path, allowlist: set[str]) -> list[str]:
    """Fail on any new coverage-padding filename or `for_90_coverage`-style test."""
    return [entry for entry in find_coverage_padding_entries(repo_root) if entry not in allowlist]


def dotted_name(node: ast.AST) -> str:
    """Return dotted attribute/name chain for an AST expression."""
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    return ".".join(reversed(parts))


def contains_mock_probe(expr: ast.AST) -> bool:
    """Return True if `expr` accesses a mock call/await probe attribute."""
    return any(
        isinstance(sub, ast.Attribute) and sub.attr in MOCK_ATTR_PROBES for sub in ast.walk(expr)
    )


def is_weak_assert(expr: ast.AST) -> bool:
    """Detect trivial smoke-only assertions (`assert True`, `assert x is not None`, `isinstance`)."""  # noqa: E501
    if isinstance(expr, ast.Constant) and bool(expr.value):
        return True
    if isinstance(expr, ast.Name):
        return True
    if isinstance(expr, ast.Compare) and len(expr.ops) == 1:
        op, comp = expr.ops[0], expr.comparators[0]
        if isinstance(op, ast.IsNot) and isinstance(comp, ast.Constant) and comp.value is None:
            return True
    return isinstance(expr, ast.Call) and dotted_name(expr.func) == "isinstance"


def is_tautological_mock_setup(call: ast.Call) -> bool:
    """Return True if `call` constructs a mock, patch, or monkeypatch attribute override."""
    dotted = dotted_name(call.func)
    if not dotted:
        return False
    tail = dotted.split(".")[-1]
    if tail in TAUTOLOGICAL_MOCK_CREATORS or ".patch." in dotted or dotted.startswith("patch."):
        return True
    return dotted in {"monkeypatch.setattr", "monkeypatch.delattr"}


def count_test_assertion_signals(
    fn: ast.FunctionDef | ast.AsyncFunctionDef,
    helpers: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] | None = None,
) -> tuple[int, int, int, int]:
    """Return `(mock_setups, real_asserts, weak_asserts, mock_asserts)` for a test function."""
    mock_setups = 0
    for dec in fn.decorator_list:
        dec_name = dotted_name(dec)
        if (
            (isinstance(dec, ast.Call) and is_tautological_mock_setup(dec))
            or dec_name.endswith(".patch")
            or dec_name == "patch"
        ):
            mock_setups += 1
    real_asserts = weak_asserts = mock_asserts = 0
    for sub in ast.walk(fn):
        if isinstance(sub, ast.Assert):
            if contains_mock_probe(sub.test):
                mock_asserts += 1
            elif is_weak_assert(sub.test):
                weak_asserts += 1
            else:
                real_asserts += 1
        elif isinstance(sub, ast.Call):
            dotted = dotted_name(sub.func)
            tail = dotted.split(".")[-1] if dotted else ""
            if is_tautological_mock_setup(sub):
                mock_setups += 1
            elif tail in MOCK_ASSERT_METHODS:
                mock_asserts += 1
            elif (
                tail in ASSERT_CALL_NAMES
                or tail in {"assertRaises", "assertWarns"}
                or tail.startswith(("assert", "_assert", "verify_", "check_"))
                or tail == "expect"
            ):
                real_asserts += 1
    if helpers and real_asserts == 0:
        for name in _called_local_names(fn):
            if name in helpers and _has_direct_assertion(helpers[name]):
                real_asserts += 1
                break
    return mock_setups, real_asserts, weak_asserts, mock_asserts


def find_tautological_mock_tests(
    repo_root: Path, *, min_mocks: int = MIN_TAUTOLOGICAL_MOCKS
) -> list[str]:
    """Return sorted `<rel>::<test_fn>` with `>= min_mocks` setups and mock-only assertions."""
    flagged: list[str] = []
    for path in _iter_python_test_files(repo_root):
        tree = parse_python_ast_cached(path)
        if tree is None:
            continue
        rel = path.relative_to(repo_root).as_posix()
        tests, helpers = _iter_test_functions(tree)
        for fn in tests:
            setups, real_asserts, _weak, mock_asserts = count_test_assertion_signals(fn, helpers)
            if setups >= min_mocks and real_asserts == 0 and mock_asserts > 0:
                flagged.append(f"{rel}::{fn.name}")
    return sorted(set(flagged))


def check_tautological_mock_tests(
    repo_root: Path, allowlist: set[str], *, min_mocks: int = MIN_TAUTOLOGICAL_MOCKS
) -> list[str]:
    """Fail on any non-allowlisted tautological mock-only Python test."""
    return [
        entry
        for entry in find_tautological_mock_tests(repo_root, min_mocks=min_mocks)
        if entry not in allowlist
    ]
