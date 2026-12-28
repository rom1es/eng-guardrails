"""Stage 1 static gate builders (Python, TypeScript, architecture spine, secrets)."""

from __future__ import annotations

import json
import shutil
import tomllib
from pathlib import Path

from eng_guardrails.core.changes import hash_file_bytes
from eng_guardrails.core.env import ToolchainEnv
from eng_guardrails.core.gate_contracts import (
    SPINE_SCRIPT_REL as SPINE_SCRIPT_REL,
)
from eng_guardrails.core.gate_contracts import (
    SPINE_WORKSPACE_REL as SPINE_WORKSPACE_REL,
)
from eng_guardrails.core.gate_contracts import (
    should_trigger_site_check as should_trigger_site_check,
)
from eng_guardrails.core.gate_contracts import (
    validate_gate_result as validate_gate_result,
)
from eng_guardrails.core.guardrails_config import expand_check_command, load_guardrails_config
from eng_guardrails.core.runner_exec import CommandResult, run_cmd

# Tool-agnostic empty default; project TS packages live in `.guardrails.toml`.
TS_PACKAGE_FILTERS: tuple[tuple[str, str], ...] = ()
_DETECT_SECRETS_EXCLUDED_FILES: frozenset[str] = frozenset(
    {"pnpm-lock.yaml", "skills-lock.json", "uv.lock"}
)


def resolve_mypy_targets(
    repo_root: Path,
    touched_files: list[str],
    *,
    pkg_roots: tuple[str, ...] | None = None,
) -> list[str]:
    """Map touched Python files to mypy `--strict` targets using `.guardrails.toml`."""
    roots = (
        pkg_roots if pkg_roots is not None else load_guardrails_config(repo_root).python_pkg_roots
    )
    if "pyproject.toml" in touched_files:
        return [p for p in roots if (repo_root / p).is_dir()]
    targets: set[str] = set()
    for rel in touched_files:
        if not rel.endswith(".py") or not (repo_root / rel).is_file():
            continue
        matched = next((pkg for pkg in roots if rel.startswith(f"{pkg}/")), None)
        if matched:
            targets.add(matched)
        elif rel.startswith("scripts/"):
            targets.add(rel)
    return sorted(targets)


def resolve_ts_packages(
    repo_root: Path,
    touched_files: list[str],
    *,
    force_all: bool,
    ts_filters: tuple[tuple[str, str], ...] | None = None,
) -> list[str]:
    """Return workspace package names requiring TS `lint` + `typecheck`."""
    filters = (
        ts_filters
        if ts_filters is not None
        else load_guardrails_config(repo_root).ts_package_filters
    )
    available = [
        (prefix, pkg_name)
        for prefix, pkg_name in filters
        if (repo_root / prefix / "package.json").is_file()
    ]
    if not available:
        return []
    if force_all or any(
        f in ("package.json", "pnpm-lock.yaml", "turbo.json") for f in touched_files
    ):
        return [pkg_name for _, pkg_name in available]

    selected: list[str] = []
    for prefix, pkg_name in available:
        if any(
            f.startswith(f"{prefix}/")
            and f.endswith((".ts", ".tsx", ".js", ".mjs", ".json", ".css"))
            for f in touched_files
        ):
            selected.append(pkg_name)
    return selected


def _has_root_package_script(repo_root: Path, script_name: str) -> bool:
    pkg_json = repo_root / "package.json"
    if not pkg_json.is_file():
        return False
    try:
        scripts = json.loads(pkg_json.read_text(encoding="utf-8")).get("scripts", {})
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(scripts, dict) and script_name in scripts


def _has_importlinter_config(repo_root: Path) -> bool:
    if (repo_root / ".importlinter").is_file():
        return True
    pyproject = repo_root / "pyproject.toml"
    if not pyproject.is_file():
        return False
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return False
    tool_tbl = data.get("tool")
    return isinstance(tool_tbl, dict) and "importlinter" in tool_tbl


def build_static_gates(
    env_info: ToolchainEnv,
    *,
    touched_files: list[str],
    no_skip: bool,
) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """Build Stage 1 check-only gates and optional warning messages."""
    root = env_info.repo_root
    cfg = load_guardrails_config(root)
    warnings: list[str] = []
    gates: list[tuple[str, list[str]]] = []

    if env_info.ruff_bin.is_file():
        gates.append(("ruff-check", [str(env_info.ruff_bin), "check", "."]))
        gates.append(("ruff-format", [str(env_info.ruff_bin), "format", "--check", "."]))
    else:
        warnings.append(
            f"WARN [static]: {env_info.ruff_bin} absent; skipping ruff-check and ruff-format"
        )

    mypy_targets = resolve_mypy_targets(root, touched_files, pkg_roots=cfg.python_pkg_roots)
    if mypy_targets:
        if env_info.mypy_bin.is_file():
            gates.append(("mypy", [str(env_info.mypy_bin), "--strict", *mypy_targets]))
        else:
            warnings.append(f"WARN [static]: {env_info.mypy_bin} absent; skipping mypy")

    if not _has_importlinter_config(root):
        warnings.append("WARN [static]: import-linter config absent; skipping lint-imports")
    elif not env_info.lint_imports_bin.is_file():
        warnings.append(f"WARN [static]: {env_info.lint_imports_bin} absent; skipping lint-imports")
    else:
        gates.append(("lint-imports", [str(env_info.lint_imports_bin)]))

    if (root / "scripts" / "export_openapi.py").is_file():
        gates.append(
            ("openapi-check", [str(env_info.python_bin), "scripts/export_openapi.py", "--check"])
        )

    if (root / "scripts" / "generate_vitest_openapi_mocks.py").is_file():
        gates.append(
            (
                "vitest-openapi-mocks",
                [str(env_info.python_bin), "scripts/generate_vitest_openapi_mocks.py", "--check"],
            )
        )

    agents_md = root / "AGENTS.md"
    if agents_md.exists() or agents_md.is_symlink():
        gates.append(
            (
                "rules-lint",
                [
                    str(env_info.python_bin),
                    "-m",
                    "eng_guardrails.core.check_agent_rules",
                    "--root",
                    str(root),
                ],
            )
        )

    if agents_md.is_file():
        gates.append(
            (
                "governance-lint",
                [
                    str(env_info.python_bin),
                    "-m",
                    "eng_guardrails.core.lint_agent_governance",
                    "--root",
                    str(root),
                ],
            )
        )

    if (root / "scripts" / "generate_test_fixture_index.py").is_file():
        gates.append(
            (
                "fixture-index",
                [str(env_info.python_bin), "scripts/generate_test_fixture_index.py", "--check"],
            )
        )

    if (root / "tests").is_dir():
        gates.append(
            (
                "lint-tests",
                [str(env_info.python_bin), "-m", "eng_guardrails.stacks.python.lint_tests"],
            )
        )

    for pkg_name in resolve_ts_packages(
        root, touched_files, force_all=no_skip, ts_filters=cfg.ts_package_filters
    ):
        gates.append((f"ts-lint:{pkg_name}", [env_info.pnpm_bin, "--filter", pkg_name, "lint"]))
        gates.append(
            (f"ts-typecheck:{pkg_name}", [env_info.pnpm_bin, "--filter", pkg_name, "typecheck"])
        )

    spine_script = root / SPINE_SCRIPT_REL
    spine_ws = root / SPINE_WORKSPACE_REL
    if spine_script.is_file() and spine_ws.is_dir():
        gates.append(
            (
                "lint-spine",
                [str(env_info.python_bin), SPINE_SCRIPT_REL, "--workspace", SPINE_WORKSPACE_REL],
            )
        )

    if should_trigger_site_check(touched_files, prefixes=cfg.site_check_prefixes) and (
        _has_root_package_script(root, "site:check")
    ):
        gates.append(("site-check", [env_info.pnpm_bin, "site:check"]))

    if _has_root_package_script(root, "ds:check"):
        gates.append(("ds-check", [env_info.pnpm_bin, "ds:check"]))

    seen_gate_names = {name for name, _ in gates}
    for extra in cfg.extra_static_checks:
        if extra.name in seen_gate_names:
            continue
        if extra.required_path and not (root / extra.required_path).exists():
            continue
        if extra.trigger_prefixes and not any(
            rel.startswith(extra.trigger_prefixes) or rel in extra.trigger_prefixes
            for rel in touched_files
        ):
            continue
        cmd = expand_check_command(
            extra.command,
            python_bin=str(env_info.python_bin),
            pnpm_bin=env_info.pnpm_bin,
            node_bin=env_info.node_bin,
        )
        gates.append((extra.name, cmd))
        seen_gate_names.add(extra.name)

    secret_scan_targets = [
        f
        for f in touched_files
        if Path(f).name not in _DETECT_SECRETS_EXCLUDED_FILES and (root / f).is_file()
    ]
    if secret_scan_targets:
        baseline = root / ".secrets.baseline"
        hook_bin = env_info.venv_dir / "bin" / "detect-secrets-hook"
        if not baseline.is_file():
            warnings.append("WARN [static]: .secrets.baseline absent; skipping detect-secrets-hook")
        elif hook_bin.exists() or shutil.which("detect-secrets-hook"):
            cmd_bin = str(hook_bin) if hook_bin.exists() else "detect-secrets-hook"
            gates.append(
                (
                    "detect-secrets",
                    [cmd_bin, "--baseline", ".secrets.baseline", *secret_scan_targets],
                )
            )

    return gates, warnings


def autofix_touched_python(
    env_info: ToolchainEnv, touched_py: list[str], sub_env: dict[str, str]
) -> list[str]:
    """Run `ruff format` and `ruff check --fix` on touched Python files without unsafe fixes."""
    if not touched_py:
        return []
    if not env_info.ruff_bin.is_file():
        print(f"WARN [static]: {env_info.ruff_bin} absent; skipping ruff autofix")
        return []
    root = env_info.repo_root
    before = {rel: hash_file_bytes(root / rel) for rel in touched_py}
    run_cmd([str(env_info.ruff_bin), "format", *touched_py], root, sub_env)
    run_cmd([str(env_info.ruff_bin), "check", "--fix", *touched_py], root, sub_env)
    return [rel for rel in touched_py if hash_file_bytes(root / rel) != before[rel]]


def run_single_cmd(cmd: list[str], cwd: Path, env: dict[str, str]) -> CommandResult:
    """Thin delegate for Stage 1 execution (easily mockable in tests)."""
    return run_cmd(cmd, cwd, env)
