"""Shared deterministic gate contracts (leaf module preventing runner import cycles)."""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from eng_guardrails.core.changes import normalize_rel_posix_path
from eng_guardrails.core.runner_exec import CommandResult

SPINE_SCRIPT_REL = "scripts/lint_spine.py"
SPINE_WORKSPACE_REL = "docs/architecture"
MAX_EXCERPT_CHARS = 800
# Tool-agnostic empty default; project Python package roots live in `.guardrails.toml`.
FULL_MYPY_PKGS: tuple[str, ...] = ()
TS_CODE_EXTS: tuple[str, ...] = (".ts", ".tsx", ".js", ".mjs", ".json", ".css")
_UI_AUDIT_TEST_SUFFIXES: tuple[str, ...] = ("-audit.test.ts", "-audit.test.tsx")
PRE_MERGE_OPTIONAL_SCRIPTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("fixture-index", "scripts/generate_test_fixture_index.py", ("--check",)),
    ("implementation-docs", "scripts/check_implementation_docs.py", ()),
    ("openapi-check", "scripts/export_openapi.py", ("--check",)),
    ("vitest-openapi-mocks", "scripts/generate_vitest_openapi_mocks.py", ("--check",)),
)


@dataclass(frozen=True, slots=True)
class GateCheckSpec:
    """Single deterministic check to execute inside the gate runner."""

    name: str
    command: list[str]
    required_path: Path | None = None
    timeout_s: int = 120


@dataclass(frozen=True, slots=True)
class GateCheckResult:
    """Recorded execution outcome for a single deterministic gate check."""

    name: str
    command: list[str]
    exit_code: int
    passed: bool
    duration_s: float
    timed_out: bool = False
    missing: bool = False
    excerpt: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize check result into a JSON-compatible dictionary."""
        return asdict(self)


def _norm_rel(path_str: str) -> str:
    return normalize_rel_posix_path(path_str)


def should_trigger_site_check(touched_files: list[str], *, prefixes: tuple[str, ...] = ()) -> bool:
    """Return True iff any touched file matches configured `site_check_prefixes`."""
    if not prefixes:
        return False
    return any(
        any(rel.startswith(p) or rel == p for p in prefixes)
        for rel in (_norm_rel(raw) for raw in touched_files)
    )


def validate_gate_result(gate_name: str, res: CommandResult) -> CommandResult:
    """Validate structured JSON output for gates whose CLI contract always exits 0."""
    if gate_name != "lint-spine" or res.returncode != 0:
        return res
    try:
        payload = json.loads(res.stdout)
    except json.JSONDecodeError as exc:
        err = res.stderr or f"lint-spine produced invalid JSON output: {exc}"
        return CommandResult(returncode=1, stdout=res.stdout, stderr=err)
    if not isinstance(payload, dict):
        return CommandResult(
            returncode=1,
            stdout=res.stdout,
            stderr=res.stderr or "lint-spine JSON must be an object",
        )
    ok = payload.get("ok") is True
    findings_cnt = int(payload.get("total_findings", 0) or 0)
    if not ok or findings_cnt > 0:
        err = res.stderr or f"lint-spine failed: ok={payload.get('ok')}, findings={findings_cnt}"
        return CommandResult(returncode=1, stdout=res.stdout, stderr=err)
    return res


def run_auto_format(
    ruff_bin: Path,
    root: Path,
    sub_env: dict[str, str],
    touched_files: list[str],
    runner: Callable[[list[str], Path, dict[str, str], int], CommandResult],
    timeout_s: int,
) -> None:
    """Deterministically run `ruff check --fix` and `ruff format` before gate specs."""
    if not ruff_bin.exists():
        return
    py_targets = [
        rel
        for rel in (_norm_rel(f) for f in touched_files)
        if rel.endswith(".py") and (root / rel).is_file()
    ]
    if py_targets:
        targets = py_targets
    elif not touched_files:
        targets = ["."]
    else:
        return
    ruff = str(ruff_bin)
    for cmd in ([ruff, "check", "--fix", *targets], [ruff, "format", *targets]):
        try:
            runner(cmd, root, sub_env, timeout_s)
        except (OSError, subprocess.TimeoutExpired):
            continue


def extract_worker_claim_passed(worker_finish: dict[str, Any] | None) -> bool | None:
    """Extract worker narrative claim solely for contradiction telemetry."""
    if not isinstance(worker_finish, dict):
        return None
    if isinstance(raw_passed := worker_finish.get("passed"), bool):
        return raw_passed
    if isinstance(raw_status := worker_finish.get("status"), str):
        norm = raw_status.strip().lower()
        if norm in {"pass", "passed", "success", "succeeded", "ok", "green"}:
            return True
        return False if norm in {"fail", "failed", "failure", "error", "red"} else None
    return None


def has_changed_python_sources(touched_files: list[str]) -> bool:
    """Return True if any touched file is a Python source under packages/, apps/, or scripts/."""
    return any(
        r.endswith(".py") and r.startswith(("packages/", "apps/", "scripts/"))
        for r in (_norm_rel(f) for f in touched_files)
    )


def resolve_gate_mypy_targets(
    root: Path,
    profile: str,
    touched_files: list[str],
    extra_mypy_targets: list[str] | None,
    *,
    pkg_roots: tuple[str, ...] | None = None,
) -> list[str]:
    """Resolve mypy `--strict` targets for `post-worker`, `post-fixer`, or `pre-merge`."""
    if pkg_roots is None:
        from eng_guardrails.core.guardrails_config import load_guardrails_config

        pkgs = load_guardrails_config(root).python_pkg_roots
    else:
        pkgs = pkg_roots
    is_pre = profile == "pre-merge"
    targets = {pkg for pkg in pkgs if is_pre and (root / pkg).is_dir()}
    prefixes = ("scripts/", "tests/") if is_pre else ("packages/", "apps/", "scripts/", "tests/")
    for raw in touched_files:
        rel = _norm_rel(raw)
        if not rel.endswith(".py") or not (root / rel).is_file():
            continue
        pkg = next((p for p in pkgs if rel.startswith(f"{p}/") and (root / p).is_dir()), None)
        if profile != "pre-merge" and pkg is not None:
            targets.add(pkg)
        elif rel.startswith(prefixes):
            targets.add(rel)
    targets.update(c for extra in (extra_mypy_targets or ()) if (c := _norm_rel(extra)))
    return sorted(targets)


def format_gate_excerpt(stdout: str | bytes | None, stderr: str | bytes | None) -> str:
    """Combine and truncate gate command output to `MAX_EXCERPT_CHARS`."""
    raw = [
        c.decode("utf-8", errors="replace") if isinstance(c, bytes) else c
        for c in (stdout, stderr)
        if c
    ]
    return "\n".join(raw).strip()[:MAX_EXCERPT_CHARS]


def expand_ts_consumer_packages(
    repo_root: Path,
    selected: list[str],
    *,
    web_package: str = "",
    web_root: str = "",
) -> list[str]:
    """Deduplicate selected TS packages and append transitive web consumer if configured."""
    expanded = list(dict.fromkeys(selected))
    if (
        web_package
        and web_root
        and web_package not in expanded
        and expanded
        and (repo_root / web_root / "package.json").is_file()
    ):
        expanded.append(web_package)
    return expanded


def collect_extra_check_items(
    root: Path,
    extra_checks: tuple[Any, ...],
    touched_files: list[str],
    existing_names: set[str],
    *,
    python_bin: str,
    pnpm_bin: str,
    node_bin: str,
) -> list[tuple[str, list[str], Path | None]]:
    """Expand declarative `.guardrails.toml` checks matching path and trigger filters."""
    from eng_guardrails.core.guardrails_config import expand_check_command

    added: list[tuple[str, list[str], Path | None]] = []
    for spec_cfg in extra_checks:
        if spec_cfg.name in existing_names:
            continue
        if spec_cfg.required_path and not (root / spec_cfg.required_path).exists():
            continue
        if spec_cfg.trigger_prefixes and not any(
            rel.startswith(spec_cfg.trigger_prefixes) or rel in spec_cfg.trigger_prefixes
            for rel in touched_files
        ):
            continue
        cmd = expand_check_command(
            spec_cfg.command, python_bin=python_bin, pnpm_bin=pnpm_bin, node_bin=node_bin
        )
        req = (root / spec_cfg.required_path) if spec_cfg.required_path else None
        added.append((spec_cfg.name, cmd, req))
        existing_names.add(spec_cfg.name)
    return added


def execute_gate_spec(
    spec: GateCheckSpec,
    root: Path,
    sub_env: dict[str, str],
    runner: Callable[[list[str], Path, dict[str, str], int], CommandResult],
) -> GateCheckResult:
    """Execute a single `GateCheckSpec` and return a structured `GateCheckResult`."""
    t0 = time.monotonic()

    def _mk(
        code: int, *, ok: bool = False, to: bool = False, mis: bool = False, msg: str = ""
    ) -> GateCheckResult:
        return GateCheckResult(
            spec.name,
            list(spec.command),
            code,
            ok,
            round(time.monotonic() - t0, 4),
            to,
            mis,
            msg[:MAX_EXCERPT_CHARS],
        )

    if spec.required_path is not None and not spec.required_path.exists():
        return _mk(127, mis=True, msg=f"Missing required path: {spec.required_path}")
    try:
        raw_res = runner(list(spec.command), root, sub_env, spec.timeout_s)
        res = validate_gate_result(spec.name, raw_res)
        msg = (
            format_gate_excerpt(res.stdout, res.stderr)
            if res.returncode != 0 or (spec.name == "ds-drift" and '"DRIFT_DETECTED"' in res.stdout)
            else ""
        )
        return _mk(res.returncode, ok=res.returncode == 0 or spec.name == "ds-drift", msg=msg)
    except subprocess.TimeoutExpired as exc:
        msg = format_gate_excerpt(exc.output, exc.stderr) or f"Timed out after {spec.timeout_s}s"
        return _mk(124, to=True, msg=msg)
    except FileNotFoundError as exc:
        return _mk(127, mis=True, msg=str(exc))


def resolve_gate_lint_tests_targets(touched_files: list[str], *, e2e_dir: str = "") -> list[str]:
    """Return sorted repo-relative test file paths from `touched_files` for scoped `lint-tests`."""
    e2e_prefix = f"{e2e_dir.rstrip('/')}/" if e2e_dir.strip() else ""
    targets: set[str] = set()
    for raw in touched_files:
        rel = _norm_rel(raw)
        if not rel:
            continue
        name = Path(rel).name
        is_py_test = rel.endswith(".py") and (
            rel.startswith("tests/") or "/tests/" in rel or name.startswith("test_")
        )
        is_ts_test = rel.endswith((".ts", ".tsx")) and (
            "/__tests__/" in rel
            or "/e2e/" in rel
            or rel.startswith("e2e/")
            or (bool(e2e_prefix) and rel.startswith(e2e_prefix))
            or ".test." in name
            or ".spec." in name
        )
        if is_py_test or is_ts_test:
            targets.add(rel)
    return sorted(targets)


def build_lint_tests_gate_item(
    py: str,
    *,
    profile: str,
    touched_files: list[str],
    scoped_files: bool,
    e2e_dir: str = "",
) -> tuple[str, list[str], Path | None] | None:
    """Build scoped `lint-tests` spec for `post-worker`/`post-fixer` `--files`, or full-repo."""
    base_cmd = [py, "-m", "eng_guardrails.stacks.python.lint_tests"]
    if scoped_files and profile in {"post-worker", "post-fixer"}:
        targets = resolve_gate_lint_tests_targets(touched_files, e2e_dir=e2e_dir)
        if not targets:
            return None
        return ("lint-tests", [*base_cmd, "--files", *targets], None)
    return ("lint-tests", base_cmd, None)


def resolve_ui_audit_test_files(
    repo_root: Path,
    touched_files: list[str],
    *,
    web_root: str = "",
    ui_roots: tuple[str, ...] = (),
) -> list[str]:
    """Return sorted web-relative POSIX paths for UI audit tests when UI code is touched."""
    if not web_root or not ui_roots:
        return []
    web_dir = repo_root / web_root
    if not (web_dir / "package.json").is_file():
        return []
    prefixes = tuple(f"{r.rstrip('/')}/" for r in ui_roots if r.strip())
    has_ui_touch = any(
        rel.startswith(prefixes) and rel.endswith(TS_CODE_EXTS)
        for rel in (_norm_rel(raw) for raw in touched_files)
    )
    if not has_ui_touch:
        return []
    tests_dir = web_dir / "src" / "__tests__"
    if not tests_dir.is_dir():
        return []
    return sorted(
        p.relative_to(web_dir).as_posix()
        for p in tests_dir.rglob("*")
        if p.is_file() and p.name.endswith(_UI_AUDIT_TEST_SUFFIXES)
    )
