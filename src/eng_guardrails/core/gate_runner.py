"""Independent zero-trust deterministic gate runner for post-worker and pre-merge checks."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from eng_guardrails.core import gate_contracts as _gate_contracts
from eng_guardrails.core.bounded_exec import DEFAULT_KILL_GRACE_S, run_bounded_command
from eng_guardrails.core.changes import detect_changed_files
from eng_guardrails.core.env import ToolchainEnv
from eng_guardrails.core.fixer_guard import evaluate_gate_fixer_guard
from eng_guardrails.core.gate_contracts import GateCheckResult, GateCheckSpec
from eng_guardrails.core.gate_fast_verdict import (
    COVERAGE_GATE_NAMES,
    clear_fast_verdict,
    load_reusable_fast_checks,
    write_fast_verdict,
    write_json_atomic,
)
from eng_guardrails.core.guardrails_config import load_guardrails_config
from eng_guardrails.core.receipts import compute_worktree_digest
from eng_guardrails.core.runner_exec import CommandResult
from eng_guardrails.core.stack_adapter import get_stack_adapter

SPINE_SCRIPT_REL = _gate_contracts.SPINE_SCRIPT_REL
SPINE_WORKSPACE_REL = _gate_contracts.SPINE_WORKSPACE_REL
_norm_rel = _gate_contracts._norm_rel
extract_worker_claim_passed = _gate_contracts.extract_worker_claim_passed
_has_changed_python_sources = _gate_contracts.has_changed_python_sources
_resolve_gate_mypy_targets = _gate_contracts.resolve_gate_mypy_targets
_format_excerpt = _gate_contracts.format_gate_excerpt
run_auto_format = _gate_contracts.run_auto_format
should_trigger_site_check = _gate_contracts.should_trigger_site_check
validate_gate_result = _gate_contracts.validate_gate_result

DEFAULT_VERDICT_REL = Path(".agent_check/gate_verdict.json")
MAX_EXCERPT_CHARS = _gate_contracts.MAX_EXCERPT_CHARS
VALID_GATE_PROFILES: frozenset[str] = frozenset({"post-worker", "post-fixer", "pre-merge"})
_FULL_MYPY_PKGS = _gate_contracts.FULL_MYPY_PKGS
_PRE_MERGE_OPTIONAL_SCRIPTS = _gate_contracts.PRE_MERGE_OPTIONAL_SCRIPTS
GateRunnerFn = Callable[[list[str], Path, dict[str, str], int], CommandResult]


@dataclass(frozen=True, slots=True)
class GateVerdict:
    """Machine-readable verdict emitted independently of worker self-reports."""

    schema_version: int
    profile: str
    passed: bool
    worker_claim_passed: bool | None
    worker_claim_contradicted: bool
    checks: tuple[GateCheckResult, ...]
    verdict_path: str
    failure_reason: str | None = None
    fixer_guard: dict[str, Any] | None = None
    worktree_digest: str | None = None
    base_rev: str | None = None
    skip_docs_site: bool | None = None
    reused_fast_verdict: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialize full gate verdict into a JSON-compatible dictionary."""
        return {**asdict(self), "checks": [chk.to_dict() for chk in self.checks]}


def write_verdict_json(verdict: GateVerdict, verdict_path: Path) -> Path:
    """Atomically persist `verdict` as JSON using a sibling temp file + `os.replace`."""
    return write_json_atomic(verdict.to_dict(), verdict_path)


def _resolve_pre_merge_coverage_inputs(
    root: Path,
    touched_files: list[str],
    coverage_xml_path: Path | None,
    *,
    base_rev: str | None = None,
) -> tuple[bool, Path | None, Path]:
    """Resolve `(has_py_changes, effective_cov_xml, patch_path)` identically for plan & run."""
    patch = root / ".agent_check" / "diff_cover.patch"
    has_py = (
        get_stack_adapter("python").build_diff_cover_patch(root, out_path=patch, base_rev=base_rev)
        if (root / ".git").exists()
        else _has_changed_python_sources(touched_files)
    )
    default_xml = root / ".agent_check" / "coverage.xml"
    eff_xml = (
        default_xml if coverage_xml_path is None and default_xml.is_file() else coverage_xml_path
    )
    return has_py, eff_xml, patch


def _build_gate_plan_impl(
    env_info: ToolchainEnv,
    *,
    profile: str,
    touched_files: list[str],
    coverage_xml_path: Path | None = None,
    extra_mypy_targets: list[str] | None = None,
    timeout_s: int = 120,
    base_rev: str | None = None,
    skip_docs_site: bool = False,
    skip_coverage: bool = False,
    scoped_files: bool = False,
) -> tuple[list[GateCheckSpec], bool, Path | None]:
    if profile not in VALID_GATE_PROFILES:
        raise ValueError(f"Unsupported gate profile: {profile!r}")
    root, py, ruff = env_info.repo_root, str(env_info.python_bin), str(env_info.ruff_bin)
    cfg = load_guardrails_config(root)
    flags = ("--no-cov", "-q", "--tb=short")
    eng = "tests/unit/test_i18n_backend_catalog_and_english_dev_audit.py"
    state = "tests/unit/test_integration_no_manual_app_state_audit.py"
    items: list[tuple[str, list[str], Path | None]] = [
        ("ruff-check", [ruff, "check", "."], env_info.ruff_bin),
        ("ruff-format", [ruff, "format", "--check", "."], env_info.ruff_bin),
        ("english-dev-audit", [py, "-m", "pytest", eng, *flags], root / eng),
        ("no-manual-app-state-audit", [py, "-m", "pytest", state, *flags], root / state),
    ]
    lt_item = _gate_contracts.build_lint_tests_gate_item(
        py,
        profile=profile,
        touched_files=touched_files,
        scoped_files=scoped_files,
        e2e_dir=cfg.lint_tests.e2e_dir or cfg.e2e_dir,
    )
    if lt_item is not None:
        items.insert(2, lt_item)
    if mypy_targets := _resolve_gate_mypy_targets(
        root, profile, touched_files, extra_mypy_targets, pkg_roots=cfg.python_pkg_roots
    ):
        mypy_spec = ("mypy", [str(env_info.mypy_bin), "--strict", *mypy_targets], env_info.mypy_bin)
        items.insert(2, mypy_spec)
    if (
        not skip_docs_site
        and (
            profile == "pre-merge"
            or should_trigger_site_check(touched_files, prefixes=cfg.site_check_prefixes)
        )
        and (root / "package.json").is_file()
    ):
        items.append(("site-check", [env_info.pnpm_bin, "site:check"], None))
    has_py_changes, effective_cov_xml = False, coverage_xml_path
    if profile in {"post-worker", "post-fixer"}:
        pnpm = env_info.pnpm_bin
        norm_touched = [_norm_rel(raw) for raw in touched_files]
        ts_pkgs = _gate_contracts.expand_ts_consumer_packages(
            root,
            get_stack_adapter("typescript").resolve_packages(
                root, norm_touched, force_all=False, ts_filters=cfg.ts_package_filters
            ),
            web_package=cfg.ts_web_package,
            web_root=cfg.ts_web_root,
        )
        for pkg in ts_pkgs:
            items.append((f"ts-typecheck:{pkg}", [pnpm, "--filter", pkg, "typecheck"], None))
        if (
            ui_audits := _gate_contracts.resolve_ui_audit_test_files(
                root, norm_touched, web_root=cfg.ts_web_root, ui_roots=cfg.ts_ui_roots
            )
        ) and cfg.ts_web_package:
            cmd = [pnpm, "--filter", cfg.ts_web_package, "exec", "vitest", "run", *ui_audits]
            items.append(("ui-vitest-audits", cmd, None))
    if profile == "pre-merge":
        items.append(("lint-imports", [str(env_info.lint_imports_bin)], env_info.lint_imports_bin))
        if (root / SPINE_SCRIPT_REL).is_file() and (root / SPINE_WORKSPACE_REL).is_dir():
            spine_cmd = [py, SPINE_SCRIPT_REL, "--workspace", SPINE_WORKSPACE_REL]
            items.append(("lint-spine", spine_cmd, root / SPINE_SCRIPT_REL))
        agents_md = root / "AGENTS.md"
        if agents_md.exists() or agents_md.is_symlink():
            items.append(
                (
                    "rules-lint",
                    [py, "-m", "eng_guardrails.core.check_agent_rules", "--root", str(root)],
                    None,
                )
            )
        if agents_md.is_file():
            items.append(
                (
                    "governance-lint",
                    [py, "-m", "eng_guardrails.core.lint_agent_governance", "--root", str(root)],
                    None,
                )
            )
        for gate_name, script_rel, extra in _PRE_MERGE_OPTIONAL_SCRIPTS:
            if skip_docs_site and gate_name == "implementation-docs":
                continue
            if (script_path := root / script_rel).is_file():
                items.append((gate_name, [py, script_rel, *extra], script_path))
        items.extend(
            _gate_contracts.collect_extra_check_items(
                root,
                cfg.extra_pre_merge_checks,
                touched_files,
                {n for n, _, _ in items},
                python_bin=py,
                pnpm_bin=env_info.pnpm_bin,
                node_bin=env_info.node_bin,
            )
        )
        if not skip_coverage:
            has_py_changes, effective_cov_xml, patch_path = _resolve_pre_merge_coverage_inputs(
                root, touched_files, coverage_xml_path, base_rev=base_rev
            )
            if has_py_changes and effective_cov_xml is not None:
                cov_args = [
                    py, "-m", "eng_guardrails.stacks.python.coverage_gate",
                    "--xml", str(effective_cov_xml), "--mode", "enforce",
                ]  # fmt: skip
                if (root / ".git").exists():
                    cov_args.extend(["--touched-only", "--repo-root", str(root)])
                    if base_rev is not None and base_rev.strip():
                        cov_args.extend(["--base-rev", base_rev.strip()])
                if touched_files:
                    cov_args.extend(["--touched-files", *touched_files])
                dc_args = [
                    py, "-m", "diff_cover.diff_cover_tool", str(effective_cov_xml),
                    "--diff-file", str(patch_path), f"--fail-under={cfg.diff_cover_min}",
                ]  # fmt: skip
                items.append(("coverage-gate", [*cov_args, "--fail-on-missing"], None))
                items.append(("diff-cover", dc_args, None))
    specs = [GateCheckSpec(n, c, r, timeout_s) for n, c, r in items]
    return specs, has_py_changes, effective_cov_xml


def build_gate_plan(
    env_info: ToolchainEnv,
    *,
    profile: str,
    touched_files: list[str],
    coverage_xml_path: Path | None = None,
    extra_mypy_targets: list[str] | None = None,
    timeout_s: int = 120,
    base_rev: str | None = None,
    skip_docs_site: bool = False,
    skip_coverage: bool = False,
    scoped_files: bool = False,
) -> list[GateCheckSpec]:
    """Build deterministic gate execution plan for `post-worker`, `post-fixer`, or `pre-merge`."""
    specs, _has_py, _eff_xml = _build_gate_plan_impl(
        env_info, profile=profile, touched_files=touched_files,
        coverage_xml_path=coverage_xml_path, extra_mypy_targets=extra_mypy_targets,
        timeout_s=timeout_s, base_rev=base_rev, skip_docs_site=skip_docs_site,
        skip_coverage=skip_coverage, scoped_files=scoped_files,
    )  # fmt: skip
    return specs


def _run_subprocess_with_timeout(
    cmd: list[str], cwd: Path, env: dict[str, str], timeout_s: int
) -> CommandResult:
    res = run_bounded_command(
        cmd,
        cwd,
        env,
        label=Path(cmd[0]).name if cmd else "gate",
        timeout_s=timeout_s,
        kill_grace_s=DEFAULT_KILL_GRACE_S,
        repo_root=cwd,
    )
    if res.timed_out:
        raise subprocess.TimeoutExpired(cmd, timeout_s, output=res.stdout, stderr=res.stderr)
    return CommandResult(
        returncode=res.returncode,
        stdout=res.stdout,
        stderr=res.stderr,
        timed_out=res.timed_out,
        log_path=res.log_path,
    )


_execute_spec = _gate_contracts.execute_gate_spec


def run_deterministic_gates(
    env_info: ToolchainEnv,
    *,
    profile: str = "post-worker",
    touched_files: list[str] | None = None,
    worker_finish: dict[str, Any] | None = None,
    verdict_path: Path | None = None,
    coverage_xml_path: Path | None = None,
    extra_mypy_targets: list[str] | None = None,
    timeout_s: int = 120,
    runner: GateRunnerFn | None = None,
    base_rev: str | None = None,
    skip_docs_site: bool = False,
    skip_coverage: bool = False,
    auto_format: bool = False,
    story_id: str | None = None,
    reuse_fast_verdict: bool = False,
    no_skip: bool = False,
    scoped_files: bool = False,
) -> GateVerdict:
    """Execute deterministic gate checks independently of worker claims and write verdict JSON."""
    root = env_info.repo_root
    target_verdict = verdict_path if verdict_path is not None else (root / DEFAULT_VERDICT_REL)
    if touched_files is not None:
        files = touched_files
    elif base_rev is not None and base_rev.strip() and (root / ".git").exists():
        files = get_stack_adapter("python").resolve_branch_touched_files(root, base_rev=base_rev)
    else:
        files = detect_changed_files(root)
    sub_env, active_runner = env_info.subprocess_env(), runner or _run_subprocess_with_timeout
    sub_env.setdefault("DEBUG_PRINT_LIMIT", "1000")
    if auto_format:
        run_auto_format(env_info.ruff_bin, root, sub_env, files, active_runner, timeout_s)
    specs, has_py_changes, effective_cov_xml = _build_gate_plan_impl(
        env_info,
        profile=profile,
        touched_files=files,
        coverage_xml_path=coverage_xml_path,
        extra_mypy_targets=extra_mypy_targets,
        timeout_s=timeout_s,
        base_rev=base_rev,
        skip_docs_site=skip_docs_site,
        skip_coverage=skip_coverage,
        scoped_files=scoped_files,
    )
    norm_base_rev = (base_rev or "").strip()
    is_pre = profile == "pre-merge"
    current_digest = (
        compute_worktree_digest(root, env_info)
        if is_pre
        and (skip_coverage or (reuse_fast_verdict and not no_skip))
        and (root / ".git").exists()
        else None
    )
    reused_fast = False
    if is_pre and not skip_coverage and reuse_fast_verdict and not no_skip and current_digest:
        non_cov_specs = [s for s in specs if s.name not in COVERAGE_GATE_NAMES]
        cov_specs = [s for s in specs if s.name in COVERAGE_GATE_NAMES]
        reused = load_reusable_fast_checks(
            root,
            worktree_digest=current_digest,
            base_rev=norm_base_rev,
            skip_docs_site=skip_docs_site,
            expected_specs=non_cov_specs,
        )
        if reused is not None:
            cov_results = [_execute_spec(spec, root, sub_env, active_runner) for spec in cov_specs]
            results = [*reused, *cov_results]
            reused_fast = True
        else:
            results = [_execute_spec(spec, root, sub_env, active_runner) for spec in specs]
    else:
        results = [_execute_spec(spec, root, sub_env, active_runner) for spec in specs]

    failure_reason: str | None = None
    if profile == "pre-merge" and not skip_coverage and has_py_changes:
        if effective_cov_xml is None:
            failure_reason = "Missing coverage XML path for pre-merge profile"
            results.append(
                GateCheckResult("coverage-gate", [], 1, False, 0.0, False, True, failure_reason)
            )
        elif not effective_cov_xml.is_file():
            failure_reason = f"Missing coverage XML file at {effective_cov_xml}"
    fg: dict[str, Any] | None = None
    if story_id and story_id.strip() and profile in {"post-worker", "post-fixer"}:
        fg, fg_reason = evaluate_gate_fixer_guard(
            root, story_id, profile=profile, checks_passed=all(r.passed for r in results)
        )
        failure_reason = failure_reason or fg_reason
    passed = all(r.passed for r in results) and failure_reason is None
    if is_pre and skip_coverage:
        if passed and current_digest is not None:
            write_fast_verdict(
                root,
                worktree_digest=current_digest,
                base_rev=norm_base_rev,
                skip_docs_site=skip_docs_site,
                checks=tuple(results),
            )
        else:
            clear_fast_verdict(root)
    claim = extract_worker_claim_passed(worker_finish)
    verdict = GateVerdict(
        1,
        profile,
        passed,
        claim,
        claim is True and not passed,
        tuple(results),
        str(target_verdict),
        failure_reason,
        fg,
        current_digest,
        norm_base_rev if is_pre else None,
        bool(skip_docs_site) if is_pre else None,
        reused_fast,
    )
    write_verdict_json(verdict, target_verdict)
    return verdict
