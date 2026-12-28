#!/usr/bin/env python3
"""Fail-closed 11-step deterministic story closure runner (`REQ-01`, `REQ-02`, `INV-4`)."""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eng_guardrails.core.close_story_helpers import (
    build_close_story_parser,
    build_fast_precheck_steps,
    build_full_step_cmd,
    format_orchestrator_conv_error,
    format_step_failure,
    has_active_bounce_state,
    has_python_diff_vs_base,
    merge_close_conv_ids,
    needs_coverage_xml_recovery,
    needs_full_no_skip_for_coverage,
    resolve_close_transcripts_dir,
    resolve_exec_conv_ids,
    resolve_plan_arg,
    sync_tlr_readme_if_present,
    validate_frontmatter_conv_ids,
)
from eng_guardrails.core.env import ToolchainEnv, resolve_repo_root, resolve_toolchain_env
from eng_guardrails.core.guardrails_config import expand_check_command, load_guardrails_config
from eng_guardrails.core.output import format_skip_line
from eng_guardrails.core.receipts import (
    compute_code_digest,
    has_full_receipt_candidates,
    has_matching_full_receipt,
)
from eng_guardrails.core.runner_exec import CommandResult, run_cmd
from eng_guardrails.core.tlr_generator_lib.lineage import TlrValidationError
from eng_guardrails.core.tlr_generator_lib.parsers import parse_plan_document, sanitize_story_slug

_REPO_ROOT = resolve_repo_root()
ALLOWED_CLOSURE_STATUSES: frozenset[str] = frozenset({"built", "done"})
CLOSE_STORY_BASE_STEPS: int = 8
CLOSE_STORY_TOTAL_STEPS: int = CLOSE_STORY_BASE_STEPS
DEFAULT_STEP_TIMEOUT_S: float = 600.0
STEP_TIMEOUTS_S: dict[str, float] = {
    "full": 1800.0,
    "pre-merge": 900.0,
}

CloseRunnerFn = Callable[[list[str], Path, dict[str, str]], CommandResult]


class CloseStoryError(ValueError):
    """Raised when `close-story` preconditions fail before running closure steps."""


@dataclass(frozen=True, slots=True)
class CloseStoryResult:
    """Outcome summary returned by `run_close_story`."""

    passed: bool
    steps_executed: int
    total_steps: int
    failed_step: str | None
    returncode: int
    message: str


def _sync_tlr_readme_if_present(repo_root: Path) -> None:
    sync_tlr_readme_if_present(repo_root)


def _run_step_default(
    cmd: list[str], cwd: Path, env: dict[str, str], timeout_s: float = DEFAULT_STEP_TIMEOUT_S
) -> CommandResult:
    return run_cmd(cmd, cwd, env, timeout_s=timeout_s)


_default_runner: CloseRunnerFn = _run_step_default


def _can_skip_full_step(
    repo_root: Path,
    env_info: ToolchainEnv,
    *,
    base_rev: str,
    no_skip: bool,
) -> tuple[bool, str | None]:
    if no_skip or not has_full_receipt_candidates(repo_root):
        return False, None
    digest = compute_code_digest(repo_root, env_info)
    has_py_changes = has_python_diff_vs_base(repo_root, base_rev=base_rev)
    if has_py_changes and has_active_bounce_state(repo_root):
        return False, None
    if has_matching_full_receipt(
        repo_root,
        digest,
        base_rev=base_rev,
        skip_docs_site=True,
        require_coverage_xml=has_py_changes,
    ):
        return True, digest
    return False, None


def validate_close_story_preconditions(
    plan_path: Path,
    *,
    base_rev_override: str | None = None,
    require_plan_conv_id: bool = False,
) -> tuple[str, str, dict[str, Any]]:
    """Verify plan existence, terminal status, `baseline_revision`, conv IDs, and AD-17 table."""
    if not plan_path.is_file():
        raise CloseStoryError(f"Missing plan file: {plan_path}")
    try:
        plan_doc = parse_plan_document(plan_path)
    except TlrValidationError as exc:
        raise CloseStoryError(str(exc)) from exc
    frontmatter = plan_doc.frontmatter
    status = str(frontmatter.get("status") or "").strip().lower()
    if status not in ALLOWED_CLOSURE_STATUSES:
        raise CloseStoryError(
            f"Plan status must be 'built' or 'done', got {status!r} ({plan_path})"
        )
    raw_base_rev = (
        base_rev_override
        if base_rev_override is not None
        else str(frontmatter.get("baseline_revision") or "")
    )
    effective_base_rev = raw_base_rev.strip()
    if not effective_base_rev or effective_base_rev.upper() == "NO_VCS":
        raise CloseStoryError(f"Missing, empty, or NO_VCS baseline_revision in {plan_path}")
    conv_errors = validate_frontmatter_conv_ids(
        frontmatter, require_plan_conv_id=require_plan_conv_id
    )
    if conv_errors:
        raise CloseStoryError(f"{'; '.join(conv_errors)} ({plan_path})")
    if plan_doc.ad17_errors:
        raise CloseStoryError(f"{'; '.join(plan_doc.ad17_errors)} ({plan_path})")
    return status, effective_base_rev, frontmatter


def build_close_story_steps(
    env_info: ToolchainEnv,
    *,
    plan_path: Path,
    base_rev: str,
    story: str | None = None,
    domain: str = "General (feature)",
    conv: str | Sequence[str] | None = None,
    transcripts_dir: str | None = None,
    mutmut_results: Path | None = None,
    date: str | None = None,
    frontmatter: dict[str, Any] | None = None,
    no_skip: bool = False,
) -> list[tuple[str, list[str]]]:
    """Construct the ordered deterministic closure sequence (8 base + declarative hooks)."""
    py = str(env_info.python_bin)
    pnpm = env_info.pnpm_bin
    node = env_info.node_bin
    root = env_info.repo_root
    cfg = load_guardrails_config(root)
    fm = frontmatter or {}
    explicit_story = sanitize_story_slug(story)
    token_story = (
        explicit_story
        or sanitize_story_slug(str(fm.get("ticket") or ""))
        or plan_path.stem.removesuffix("-plan")
    )
    resolved_tdir = resolve_close_transcripts_dir(transcripts_dir)
    conv_ids = merge_close_conv_ids(fm, conv, transcripts_dir=resolved_tdir)

    token_cmd = [py, "-m", "eng_guardrails.core.agent_token_report"]
    if resolved_tdir is not None:
        token_cmd.extend(["--transcripts-dir", resolved_tdir])
    for cid in conv_ids:
        token_cmd.extend(["--conv", cid])
    token_cmd.extend(["--format", "json", "--output", ".agent_check/token_report.json"])

    tlr_cmd = [py, "-m", "eng_guardrails.core.generate_story_tlr", "--repo-root", str(root)]
    if explicit_story:
        tlr_cmd.extend(["--story", explicit_story])
    tlr_cmd.extend([
        "--plan", resolve_plan_arg(root, plan_path), "--domain", domain,
        "--gate-verdict", ".agent_check/gate_verdict.json",
        "--token-report-json", ".agent_check/token_report.json",
        "--base-rev", base_rev,
    ])  # fmt: skip
    if date and date.strip():
        tlr_cmd.extend(["--date", date.strip()])
    resolved_mutmut: Path | None = mutmut_results
    if resolved_mutmut is None and token_story:
        candidate = root / ".agent_check" / "tmp" / f"mutmut-results-{token_story}.json"
        if candidate.is_file():
            resolved_mutmut = candidate
    if resolved_mutmut is not None:
        tlr_cmd.extend(["--mutmut-results", str(resolved_mutmut)])
    tlr_cmd.append("--sync-index")

    ruff = str(env_info.ruff_bin)
    pre_merge_cmd = [
        py, "-m", "eng_guardrails.core.agent_check", "gate", "--profile", "pre-merge",
        "--base-rev", base_rev, "--skip-docs-site",
    ]  # fmt: skip
    no_skip_flag = ["--no-skip"] if no_skip else []
    full_cmd = build_full_step_cmd(env_info, base_rev=base_rev, no_skip=no_skip)
    step6_cmd = pre_merge_cmd if no_skip else [*pre_merge_cmd, "--reuse-fast-verdict"]
    fast_prechecks = build_fast_precheck_steps(env_info, base_rev=base_rev)
    steps: list[tuple[str, list[str]]] = [
        ("ruff-check", [ruff, "check", "."]),
        ("ruff-format", [ruff, "format", "--check", "."]),
        *fast_prechecks,
        ("pre-merge-fast", [*pre_merge_cmd, "--skip-coverage"]),
        ("budget", [py, "-m", "eng_guardrails.core.agent_check", "budget", *no_skip_flag]),
        ("full", full_cmd),
        ("pre-merge", step6_cmd),
        ("token-report", token_cmd),
        ("generate-tlr", tlr_cmd),
    ]
    for spec in cfg.closure.post_tlr_steps:
        if spec.required_path and not (root / spec.required_path).exists():
            continue
        cmd = expand_check_command(spec.command, python_bin=py, pnpm_bin=pnpm, node_bin=node)
        steps.append((spec.name, cmd))
    return steps


def run_close_story(
    *,
    plan_path: Path,
    repo_root: Path,
    story: str | None = None,
    domain: str = "General (feature)",
    conv: str | Sequence[str] | None = None,
    transcripts_dir: str | None = None,
    mutmut_results: Path | None = None,
    base_rev: str | None = None,
    date: str | None = None,
    no_skip: bool = False,
    env_info: ToolchainEnv | None = None,
    runner: CloseRunnerFn | None = None,
) -> CloseStoryResult:
    """Validate closure preconditions and execute configured steps sequentially (fail-fast)."""
    resolved_root = repo_root.resolve()
    resolved_plan = plan_path if plan_path.is_absolute() else (resolved_root / plan_path)
    cfg = load_guardrails_config(resolved_root)
    expected_total = CLOSE_STORY_BASE_STEPS + len(cfg.closure.post_tlr_steps)
    try:
        resolved_tdir = resolve_close_transcripts_dir(transcripts_dir)
        tdir_path = Path(resolved_tdir).expanduser() if resolved_tdir is not None else None
        has_transcripts_dir = tdir_path is not None and tdir_path.is_dir()
        _, effective_base_rev, fm = validate_close_story_preconditions(
            resolved_plan, base_rev_override=base_rev, require_plan_conv_id=has_transcripts_dir
        )
        if orch_err := format_orchestrator_conv_error(fm, conv, transcripts_dir=resolved_tdir):
            raise CloseStoryError(orch_err)
        if has_transcripts_dir and not resolve_exec_conv_ids(
            conv, frontmatter=fm, transcripts_dir=resolved_tdir
        ):
            raise CloseStoryError(
                "Missing execution conversation ID (--conv, exec_conv_ids, or "
                "ANTIGRAVITY_CONVERSATION_ID) while transcripts directory exists; "
                "plan_conv_id alone is insufficient."
            )
        active_env = env_info if env_info is not None else resolve_toolchain_env(resolved_root)
    except (CloseStoryError, RuntimeError) as exc:
        return CloseStoryResult(
            passed=False,
            steps_executed=0,
            total_steps=expected_total,
            failed_step="preconditions",
            returncode=1,
            message=str(exc),
        )

    steps = build_close_story_steps(
        active_env,
        plan_path=resolved_plan,
        base_rev=effective_base_rev,
        story=story,
        domain=domain,
        conv=conv,
        transcripts_dir=transcripts_dir,
        mutmut_results=mutmut_results,
        date=date,
        frontmatter=fm,
        no_skip=no_skip,
    )
    for spec in cfg.closure.post_tlr_steps:
        if spec.required_path and not (resolved_root / spec.required_path).exists():
            print(f"WARN [close-story]: {spec.required_path} absent; skipping {spec.name}")
    sub_env = active_env.subprocess_env()
    if resolved_tdir is not None:
        sub_env["ENG_GUARDRAILS_TRANSCRIPTS_DIR"] = resolved_tdir
    skip_full, full_digest = _can_skip_full_step(
        resolved_root, active_env, base_rev=effective_base_rev, no_skip=no_skip
    )

    def _exec(step_cmd: list[str], step_key: str) -> CommandResult:
        if runner is not None:
            return runner(step_cmd, resolved_root, sub_env)
        if _default_runner is _run_step_default:
            timeout_s = STEP_TIMEOUTS_S.get(step_key, DEFAULT_STEP_TIMEOUT_S)
            return _run_step_default(step_cmd, resolved_root, sub_env, timeout_s=timeout_s)
        return _default_runner(step_cmd, resolved_root, sub_env)

    executed_count = 0
    full_ran_no_skip = False
    for idx, (step_name, cmd) in enumerate(steps, start=1):
        if step_name == "full" and skip_full and full_digest is not None:
            print(format_skip_line("full", full_digest))
            continue
        if (
            step_name == "full"
            and not no_skip
            and needs_full_no_skip_for_coverage(resolved_root, base_rev=effective_base_rev)
        ):
            cmd = build_full_step_cmd(active_env, base_rev=effective_base_rev, no_skip=True)
        if step_name == "pre-merge" and needs_coverage_xml_recovery(
            resolved_root, base_rev=effective_base_rev
        ):
            if not full_ran_no_skip:
                rec_cmd = build_full_step_cmd(active_env, base_rev=effective_base_rev, no_skip=True)
                rec_res = _exec(rec_cmd, "full")
                full_ran_no_skip = True
                if rec_res.returncode != 0:
                    return CloseStoryResult(
                        False,
                        executed_count,
                        len(steps),
                        "full-coverage-recovery",
                        rec_res.returncode or 1,
                        format_step_failure(rec_res, "coverage recovery"),
                    )
            if needs_coverage_xml_recovery(resolved_root, base_rev=effective_base_rev):
                return CloseStoryResult(
                    False,
                    executed_count,
                    len(steps),
                    "full-coverage-recovery",
                    1,
                    "missing or empty .agent_check/coverage.xml after full --no-skip",
                )
        executed_count += 1
        res = _exec(cmd, step_name)
        if step_name == "full" and "--no-skip" in cmd:
            full_ran_no_skip = True
        if step_name == "generate-tlr" and res.returncode == 0:
            _sync_tlr_readme_if_present(resolved_root)
        if res.returncode != 0:
            return CloseStoryResult(
                False,
                executed_count,
                len(steps),
                step_name,
                res.returncode or 1,
                format_step_failure(res, f"step {idx}/{len(steps)} ({step_name})"),
            )

    label = (
        sanitize_story_slug(story)
        or sanitize_story_slug(str(fm.get("ticket") or ""))
        or resolved_plan.stem
    )
    summary_msg = (
        f"{executed_count}/{len(steps)} steps executed (skipped full: {full_digest[:12]})"
        f" for {label}"
        if skip_full and full_digest is not None
        else f"{len(steps)}/{len(steps)} steps completed for {label}"
    )
    return CloseStoryResult(
        passed=True,
        steps_executed=executed_count,
        total_steps=len(steps),
        failed_step=None,
        returncode=0,
        message=summary_msg,
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `agent_check.py close-story`."""
    args = build_close_story_parser(_REPO_ROOT).parse_args(argv)
    result = run_close_story(
        plan_path=args.plan,
        repo_root=args.root,
        story=args.story,
        domain=args.domain,
        conv=args.conv,
        transcripts_dir=args.transcripts_dir,
        mutmut_results=args.mutmut_results,
        base_rev=args.base_rev,
        date=args.date,
        no_skip=args.no_skip,
    )
    if not result.passed:
        print(f"FAIL [close-story]: {result.message}", file=sys.stderr)
        return result.returncode
    print(f"PASS [close-story]: {result.message}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
