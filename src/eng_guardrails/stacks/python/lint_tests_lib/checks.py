"""AST/file checks for fake SQL engines, `test_story_*` ratchet, and proportionality."""

from __future__ import annotations

import ast
import re
import subprocess
import tomllib
from pathlib import Path

from eng_guardrails.core.guardrails_config import load_guardrails_config

_EXCLUDED_STORY_PARTS: frozenset[str] = frozenset(
    {"__pycache__", "node_modules", ".venv", "dist", "generated", ".git"}
)
_NON_PROD_TOP_DIRS: frozenset[str] = frozenset(
    {
        "tests",
        "test",
        "scripts",
        "docs",
        "build",
        "dist",
        "node_modules",
        "__pycache__",
        "htmlcov",
        "site",
        "bmad-module",
        "skills",
        "plugin",
    }
)
STORY_OR_EPIC_FILE_RE = re.compile(r"^test_story_", re.IGNORECASE)

FAKE_SQL_CLASS_NAMES: frozenset[str] = frozenset(
    {"FakeSqlEngine", "_FakeEngine", "FakeSqlResult", "_FakeSqlResult"}
)
SQL_DISPATCH_VERBS: tuple[str, ...] = ("SELECT ", "INSERT ", "UPDATE ", "DELETE ", "FROM ")
SQL_METHODS: frozenset[str] = frozenset(
    {
        "execute",
        "scalars",
        "scalar",
        "scalar_one",
        "scalar_one_or_none",
        "mappings",
        "fetchall",
        "fetchone",
        "begin",
        "connect",
        "commit",
        "rollback",
    }
)


def _has_fake_sql_engine_ast(source: str) -> bool:
    """Return True if Python source defines or imports a fake SQL engine or SQL dispatcher."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            if node.name in FAKE_SQL_CLASS_NAMES:
                return True
            name_low = node.name.lower()
            is_inmemory = "inmemory" in name_low or "in_memory" in name_low
            has_fake_prefix = "fake" in name_low
            has_stub_or_mock_sql = (
                ("stub" in name_low or "mock" in name_low) and "sql" in name_low and not is_inmemory
            )
            if has_fake_prefix or has_stub_or_mock_sql:
                if any(
                    k in name_low
                    for k in (
                        "engine",
                        "session",
                        "sqlresult",
                        "sql_result",
                        "sqlconn",
                        "mappingsresult",
                    )
                ):
                    return True
                if "sql" in name_low:
                    method_names = {
                        item.name
                        for item in node.body
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                    }
                    if method_names & SQL_METHODS:
                        return True
        elif isinstance(node, ast.ImportFrom):
            if node.module and "_fake_sql_engine" in node.module:
                return True
            if any(alias.name in FAKE_SQL_CLASS_NAMES for alias in node.names):
                return True
        elif isinstance(node, ast.AsyncFunctionDef) and node.name == "execute":
            seg = ast.get_source_segment(source, node) or ""
            upper_seg = seg.upper()
            if sum(1 for v in SQL_DISPATCH_VERBS if v in upper_seg) >= 2:
                return True
    return False


def find_fake_sql_engine_files(repo_root: Path) -> list[str]:
    """Return sorted `tests/unit/` relative paths containing fake SQL engines."""
    unit_dir = repo_root / "tests" / "unit"
    if not unit_dir.is_dir():
        return []
    found: list[str] = []
    for path in sorted(unit_dir.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if _has_fake_sql_engine_ast(text):
            found.append(path.relative_to(repo_root).as_posix())
    return found


def check_fake_sql_engines(repo_root: Path, allowlist: set[str]) -> list[str]:
    """Fail on any `tests/unit/` file with fake SQL engines beyond `allowlist`."""
    current = find_fake_sql_engine_files(repo_root)
    return [rel for rel in current if rel not in allowlist]


def find_story_test_files(repo_root: Path, *, roots: tuple[str, ...] | None = None) -> list[str]:
    """Return sorted case-insensitive `^test_story_` paths across configured roots."""
    scan_roots = (
        roots
        if roots is not None
        else load_guardrails_config(repo_root).lint_tests.story_test_roots
    )
    found: set[str] = set()
    for rel_root in scan_roots:
        base = repo_root / rel_root
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if not p.is_file():
                continue
            if any(part in _EXCLUDED_STORY_PARTS for part in p.parts):
                continue
            if STORY_OR_EPIC_FILE_RE.search(p.name):
                found.add(p.relative_to(repo_root).as_posix())
    return sorted(found)


def check_legacy_story_test_files(
    repo_root: Path, allowlist: set[str], *, roots: tuple[str, ...] | None = None
) -> list[str]:
    """Fail on any `^test_story_` file (case-insensitive) beyond `allowlist`."""
    current = find_story_test_files(repo_root, roots=roots)
    return [rel for rel in current if rel not in allowlist]


def resolve_prod_py_roots(repo_root: Path) -> tuple[str, ...]:
    """Resolve production Python source directories from config or repository layout."""
    cfg = load_guardrails_config(repo_root)
    if cfg.lint_tests.prod_py_roots:
        return cfg.lint_tests.prod_py_roots
    if cfg.python_src_roots:
        return cfg.python_src_roots
    if cfg.python_pkg_roots:
        return cfg.python_pkg_roots

    found: list[str] = []

    def _add(rel: str) -> None:
        cleaned = rel.strip().replace("\\", "/")
        while cleaned.startswith("./"):
            cleaned = cleaned[2:]
        cleaned = cleaned.strip("/")
        if not cleaned or cleaned == "." or cleaned in found:
            return
        if (repo_root / cleaned).is_dir():
            found.append(cleaned)

    pyproject = repo_root / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            data = {}
        pkg_dir = data.get("tool", {}).get("setuptools", {}).get("package-dir")
        if isinstance(pkg_dir, dict) and isinstance(pkg_dir.get(""), str):
            _add(pkg_dir[""])

    if (repo_root / "src").is_dir():
        _add("src")

    for base in ("apps", "packages"):
        base_dir = repo_root / base
        if not base_dir.is_dir():
            continue
        for child in sorted(base_dir.iterdir()):
            if child.is_dir() and (child / "src").is_dir():
                _add(f"{base}/{child.name}/src")

    if not found:
        for child in sorted(repo_root.iterdir()):
            if (
                child.is_dir()
                and not child.name.startswith(".")
                and child.name not in _NON_PROD_TOP_DIRS
                and (child / "__init__.py").is_file()
            ):
                _add(child.name)

    return tuple(found)


def _count_lines_in_roots(repo_root: Path, rel_dirs: tuple[str, ...], exts: tuple[str, ...]) -> int:
    total = 0
    excluded = {"node_modules", "__pycache__", ".venv", "generated", "build", "dist", ".git"}
    for rel_dir in rel_dirs:
        base = repo_root / rel_dir
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p.suffix not in exts:
                continue
            if any(part in excluded for part in p.parts):
                continue
            try:
                total += len(p.read_text(encoding="utf-8", errors="replace").splitlines())
            except OSError:
                continue
    return total


def compute_proportionality_report(repo_root: Path) -> tuple[int, int, float]:
    """Return `(test_loc, prod_loc, ratio)` as a non-blocking test-to-code metric."""
    lt = load_guardrails_config(repo_root).lint_tests
    prod_py_roots = resolve_prod_py_roots(repo_root)
    prod_loc = _count_lines_in_roots(repo_root, prod_py_roots, (".py",)) + _count_lines_in_roots(
        repo_root, lt.prod_ts_roots, (".ts", ".tsx")
    )
    ts_test_loc = _count_lines_in_roots(repo_root, lt.ts_test_roots, (".ts", ".tsx"))
    py_test_loc = _count_lines_in_roots(repo_root, ("tests",), (".py",))
    test_loc = py_test_loc + ts_test_loc
    effective_prod = max(1, prod_loc - ts_test_loc)
    return test_loc, effective_prod, round(test_loc / effective_prod, 2)


def collect_relocated_test_assertions(
    repo_root: Path, assert_re: re.Pattern[str]
) -> dict[str, list[int]]:
    """Map basename -> assertion counts for new/untracked sibling-package test files."""
    proc = subprocess.run(
        ["git", "status", "--porcelain=v1", "-uall"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout:
        return {}
    found: dict[str, list[int]] = {}
    for line in proc.stdout.splitlines():
        if len(line) < 4:
            continue
        code = line[:2]
        if "?" not in code and "A" not in code and "R" not in code:
            continue
        rel = line[3:].split(" -> ")[-1].strip().strip('"')
        parts = Path(rel).parts
        if len(parts) < 3 or parts[0] == "tests" or "tests" not in parts[1:]:
            continue
        target = repo_root / rel
        if not target.is_file() or not target.name.startswith("test_"):
            continue
        cnt = sum(
            1
            for ln in target.read_text(encoding="utf-8", errors="replace").splitlines()
            if assert_re.match(ln)
        )
        found.setdefault(target.name, []).append(cnt)
    return found


def compute_modified_dir_surplus(
    removed_by_file: dict[str, int],
    added_by_file: dict[str, int],
    deleted_files: set[str],
) -> dict[str, int]:
    """Sum net added assertions across non-deleted modified files per parent directory."""
    surplus: dict[str, int] = {}
    for rel_m, add_m in added_by_file.items():
        if rel_m in deleted_files:
            continue
        net = add_m - removed_by_file.get(rel_m, 0)
        if net > 0:
            dk = str(Path(rel_m).parent)
            surplus[dk] = surplus.get(dk, 0) + net
    return surplus


def consume_relocated_deletion(
    rel: str,
    removed_cnt: int,
    relocated: dict[str, list[int]],
    dir_surplus: dict[str, int],
) -> bool:
    """Return True when a deleted test's assertions are preserved in a sibling package."""
    candidates = relocated.get(Path(rel).name, [])
    if not candidates:
        return False
    reloc_cnt = candidates.pop(0)
    if reloc_cnt >= removed_cnt:
        return True
    dir_key = str(Path(rel).parent)
    surplus = dir_surplus.get(dir_key, 0)
    if reloc_cnt + surplus >= removed_cnt:
        dir_surplus[dir_key] = surplus - (removed_cnt - reloc_cnt)
        return True
    return False
