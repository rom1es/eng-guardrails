"""Helpers for `close_story.py` pre-checks, telemetry defaults, and coverage recovery."""

from __future__ import annotations

import argparse
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from eng_guardrails.core.env import ToolchainEnv
from eng_guardrails.core.gate_contracts import resolve_gate_mypy_targets
from eng_guardrails.core.receipts import BounceDecision, evaluate_bounce_rule
from eng_guardrails.core.runner_exec import CommandResult
from eng_guardrails.core.stack_adapter import get_stack_adapter
from eng_guardrails.core.token_discovery import default_transcripts_dir
from eng_guardrails.core.token_kpi import (
    extract_conv_ids_field,
    normalize_conv_ids,
    validate_conv_id_list,
)
from eng_guardrails.core.workflow_discovery import extract_run_workflow_windows

ORCHESTRATOR_CONV_ENV = "ENG_GUARDRAILS_ORCHESTRATOR_CONV_ID"


def sync_tlr_readme_if_present(repo_root: Path) -> None:
    """Regenerate the TLR index README via target-repo subprocess when present."""
    import subprocess

    from eng_guardrails.core.env import resolve_toolchain_env
    from eng_guardrails.core.guardrails_config import load_guardrails_config

    tlr_script = repo_root / "scripts" / "generate_tlr_index.py"
    cfg = load_guardrails_config(repo_root)
    tlr_rel = cfg.closure.tlr_dir or "docs/implementation-artifacts/tech-lead-reports"
    tlr_dir = repo_root / tlr_rel
    if not tlr_script.is_file() or not tlr_dir.is_dir():
        return
    if not (any(tlr_dir.glob("*-tech-lead-report.md")) or (tlr_dir / "README.md").is_file()):
        return
    tc = resolve_toolchain_env(repo_root)
    subprocess.run(
        [str(tc.python_bin), str(tlr_script)],
        cwd=repo_root,
        env=tc.subprocess_env(),
        check=False,
    )


def resolve_close_transcripts_dir(transcripts_dir: str | None) -> str | None:
    """Resolve transcripts dir from CLI, env, or existing default brain dir, else `None`."""
    if transcripts_dir is not None and transcripts_dir.strip():
        return transcripts_dir.strip()
    env_dir = os.environ.get("ENG_GUARDRAILS_TRANSCRIPTS_DIR", "").strip()
    if env_dir:
        return env_dir
    default_dir = default_transcripts_dir()
    return str(default_dir) if default_dir is not None else None


def is_workflow_orchestrator_conv(conv_id: str, transcripts_dir: Path | str | None) -> bool:
    """Return True when `conv_id`'s transcript contains `run_workflow` invocations."""
    if not conv_id or not transcripts_dir:
        return False
    tdir = Path(transcripts_dir).expanduser()
    if not tdir.is_dir():
        return False
    candidates = (
        tdir / conv_id / ".system_generated" / "logs" / "transcript.jsonl",
        tdir / conv_id / "transcript.jsonl",
        tdir / f"{conv_id}.jsonl",
    )
    for path in candidates:
        if not path.is_file():
            continue
        try:
            windows, _ = extract_run_workflow_windows(path)
        except OSError:
            return False
        if windows:
            return True
    return False


def _configured_orchestrator_ids(env: Mapping[str, str] | None = None) -> set[str]:
    env_map = os.environ if env is None else env
    return set(normalize_conv_ids(env_map.get(ORCHESTRATOR_CONV_ENV)))


def find_orchestrator_conv_ids(
    conv_ids: Sequence[str],
    *,
    transcripts_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[str]:
    """Return normalized IDs from `conv_ids` that belong to a shared workflow orchestrator."""
    configured = _configured_orchestrator_ids(env)
    return [
        cid
        for cid in normalize_conv_ids(conv_ids)
        if cid in configured or is_workflow_orchestrator_conv(cid, transcripts_dir)
    ]


def collect_explicit_close_conv_ids(
    frontmatter: Mapping[str, Any],
    conv: str | Sequence[str] | None,
) -> list[str]:
    """Collect explicit `plan_conv_id`, `exec_conv_ids`, and `--conv` IDs."""
    return normalize_conv_ids(
        [
            *extract_conv_ids_field(frontmatter, "plan_conv_id"),
            *extract_conv_ids_field(frontmatter, "exec_conv_ids"),
            *([conv] if isinstance(conv, str) else list(conv or [])),
        ]
    )


def format_orchestrator_conv_error(
    frontmatter: Mapping[str, Any],
    conv: str | Sequence[str] | None,
    *,
    transcripts_dir: Path | str | None = None,
) -> str | None:
    """Return an error string when explicit story conv IDs include a workflow orchestrator."""
    orch_ids = find_orchestrator_conv_ids(
        collect_explicit_close_conv_ids(frontmatter, conv), transcripts_dir=transcripts_dir
    )
    if not orch_ids:
        return None
    return (
        f"Shared run_workflow orchestrator UUID(s) ({', '.join(orch_ids)}) must not be "
        "included in per-story plan_conv_id, exec_conv_ids, or --conv."
    )


def filter_ambient_worker_conv_ids(
    raw_env: str | None,
    *,
    transcripts_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[str]:
    """Normalize ambient env conv IDs while excluding shared `run_workflow` orchestrators."""
    configured = _configured_orchestrator_ids(env)
    return [
        cid
        for cid in normalize_conv_ids(raw_env)
        if cid not in configured and not is_workflow_orchestrator_conv(cid, transcripts_dir)
    ]


def resolve_exec_conv_ids(
    conv: str | Sequence[str] | None,
    *,
    frontmatter: Mapping[str, Any] | None = None,
    transcripts_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[str]:
    """Merge frontmatter `exec_conv_ids`, `--conv`, and non-orchestrator ambient env conv ID."""
    env_map = os.environ if env is None else env
    fm_exec = extract_conv_ids_field(frontmatter, "exec_conv_ids") if frontmatter else []
    exec_list = [conv] if isinstance(conv, str) else list(conv or [])
    cli_convs = normalize_conv_ids(exec_list)
    ambient_worker_convs = filter_ambient_worker_conv_ids(
        env_map.get("ANTIGRAVITY_CONVERSATION_ID"),
        transcripts_dir=transcripts_dir,
        env=env_map,
    )
    return normalize_conv_ids([*fm_exec, *cli_convs, *ambient_worker_convs])


def validate_frontmatter_conv_ids(
    frontmatter: Mapping[str, Any],
    *,
    require_plan_conv_id: bool,
) -> list[str]:
    """Validate `plan_conv_id` (when required) and optional `exec_conv_ids` frontmatter."""
    errors: list[str] = []
    if require_plan_conv_id:
        errors.extend(
            validate_conv_id_list(
                extract_conv_ids_field(frontmatter, "plan_conv_id"),
                field_name="plan_conv_id",
                required=True,
            )
        )
    errors.extend(
        validate_conv_id_list(
            extract_conv_ids_field(frontmatter, "exec_conv_ids"),
            field_name="exec_conv_ids",
            required=False,
        )
    )
    return errors


def merge_close_conv_ids(
    frontmatter: Mapping[str, Any],
    conv: str | Sequence[str] | None,
    *,
    transcripts_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[str]:
    """Merge deduplicated `plan_conv_id`, `exec_conv_ids`, CLI, and worker env conv IDs."""
    return normalize_conv_ids(
        [
            *extract_conv_ids_field(frontmatter, "plan_conv_id"),
            *resolve_exec_conv_ids(
                conv, frontmatter=frontmatter, transcripts_dir=transcripts_dir, env=env
            ),
        ]
    )


def resolve_plan_arg(repo_root: Path, plan_path: Path) -> str:
    """Return repo-relative POSIX path for `plan_path` when inside `repo_root`."""
    try:
        return plan_path.relative_to(repo_root).as_posix()
    except ValueError:
        return str(plan_path)


def resolve_close_touched_files(repo_root: Path, *, base_rev: str | None) -> list[str]:
    """Return changed worktree and branch files vs `base_rev`, failing open to `[]`."""
    try:
        return get_stack_adapter("python").resolve_branch_touched_files(
            repo_root, base_rev=base_rev
        )
    except (OSError, ValueError):
        return []


def build_fast_precheck_steps(
    env_info: ToolchainEnv, *, base_rev: str | None
) -> list[tuple[str, list[str]]]:
    """Build fast touched `mypy --strict` and impacted `ts-typecheck:<pkg>` steps."""
    root = env_info.repo_root
    touched = resolve_close_touched_files(root, base_rev=base_rev)
    if not touched:
        return []
    steps: list[tuple[str, list[str]]] = []
    mypy_targets = resolve_gate_mypy_targets(root, "post-worker", touched, None)
    if mypy_targets:
        steps.append(("mypy", [str(env_info.mypy_bin), "--strict", *mypy_targets]))
    for pkg_name in get_stack_adapter("typescript").resolve_packages(
        root, touched, force_all=False
    ):
        steps.append(
            (f"ts-typecheck:{pkg_name}", [env_info.pnpm_bin, "--filter", pkg_name, "typecheck"])
        )
    return steps


def has_python_diff_vs_base(repo_root: Path, *, base_rev: str) -> bool:
    """Return True when the repo has Python diff hunks relative to `base_rev`."""
    if not (repo_root / ".git").exists():
        return False
    try:
        return get_stack_adapter("python").build_diff_cover_patch(
            repo_root,
            out_path=repo_root / ".agent_check" / "diff_cover.patch",
            base_rev=base_rev,
        )
    except (OSError, ValueError):
        return True  # fail closed when `.git` exists so coverage recovery still runs


def has_active_bounce_state(repo_root: Path) -> bool:
    """Return True when `.agent_check/state/last_failure.json` triggers bounce mode."""
    return evaluate_bounce_rule(repo_root).mode != BounceDecision.NONE


def has_non_empty_coverage_xml(repo_root: Path) -> bool:
    """Return True when `.agent_check/coverage.xml` exists and is non-empty."""
    cov_xml = repo_root / ".agent_check" / "coverage.xml"
    return cov_xml.is_file() and cov_xml.stat().st_size > 0


def needs_full_no_skip_for_coverage(repo_root: Path, *, base_rev: str) -> bool:
    """Return True when Python changes require `full --no-skip` due to bounce or missing XML."""
    if not has_python_diff_vs_base(repo_root, base_rev=base_rev):
        return False
    return has_active_bounce_state(repo_root) or not has_non_empty_coverage_xml(repo_root)


def needs_coverage_xml_recovery(repo_root: Path, *, base_rev: str) -> bool:
    """Return True when Python changes lack a non-empty `coverage.xml` before `pre-merge`."""
    return has_python_diff_vs_base(repo_root, base_rev=base_rev) and not (
        has_non_empty_coverage_xml(repo_root)
    )


def format_step_failure(detail_source: CommandResult, prefix: str) -> str:
    """Format a compact single-line tail for a failed `close-story` command."""
    detail = (detail_source.stderr or detail_source.stdout).strip().splitlines()
    tail = f": {detail[-1]}" if detail else ""
    return f"{prefix} exited {detail_source.returncode}{tail}"


def build_close_story_parser(default_root: Path) -> argparse.ArgumentParser:
    """Build the CLI argument parser for `agent_check.py close-story`."""
    parser = argparse.ArgumentParser(
        prog="agent_check.py close-story",
        description="Run deterministic story closure (`ruff-check` through post-TLR steps).",
    )
    parser.add_argument("--plan", type=Path, required=True, help="Path to `<leaf-stem>-plan.md`.")
    parser.add_argument("--story", default=None, help="Optional story ID for TLR & telemetry.")
    parser.add_argument("--domain", default="General (feature)", help="Domain label for TLR.")
    parser.add_argument("--conv", action="append", default=[], help="Root conv UUID(s).")
    parser.add_argument("--transcripts-dir", default=None, help="Override transcripts dir.")
    parser.add_argument("--mutmut-results", type=Path, default=None, help="Optional mutmut JSON.")
    parser.add_argument("--base-rev", default=None, help="Override `baseline_revision` SHA.")
    parser.add_argument("--date", default=None, help="Override TLR date (`YYYY-MM-DD`).")
    parser.add_argument("--no-skip", action="store_true", default=False, help="Disable reuse.")
    parser.add_argument("--root", type=Path, default=default_root, help="Repository root path.")
    return parser


def build_full_step_cmd(env_info: ToolchainEnv, *, base_rev: str, no_skip: bool) -> list[str]:
    """Construct the `agent_check.py full` CLI invocation for `close-story`."""
    cmd = [
        str(env_info.python_bin),
        "-m",
        "eng_guardrails.core.agent_check",
        "full",
        "--base-rev",
        base_rev,
        "--skip-docs-site",
    ]
    if no_skip:
        cmd.append("--no-skip")
    return cmd
