#!/usr/bin/env python3
"""Thin CLI adapter dispatching `bmod-eng-guardrails` subcommands to `eng_guardrails`."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

SUBCOMMAND_MODULES: dict[str, tuple[str, tuple[str, ...]]] = {
    "preflight": ("eng_guardrails.core.preflight_story_scope", ()),
    "scout": ("eng_guardrails.core.scout_pack", ()),
    "gate": ("eng_guardrails.core.agent_check", ("gate",)),
    "lint-tests": ("eng_guardrails.stacks.python.lint_tests", ()),
    "lint-rules": ("eng_guardrails.core.check_agent_rules", ()),
    "lint-governance": ("eng_guardrails.core.lint_agent_governance", ()),
    "lint-spine": ("scripts/lint_spine.py", ()),
    "budget": ("eng_guardrails.core.agent_check", ("budget",)),
    "stage-diff": ("eng_guardrails.core.agent_check", ("stage-diff",)),
    "token-report": ("eng_guardrails.core.agent_token_report", ()),
    "generate-tlr": ("eng_guardrails.core.generate_story_tlr", ()),
}


def resolve_repo_root(start: Path | None = None) -> Path:
    """Locate repository root by walking upward for `.guardrails.toml`, `scripts/`, or `.git`."""
    anchor = (start or Path.cwd()).resolve()
    for candidate in (anchor, *anchor.parents):
        if (
            (candidate / ".guardrails.toml").is_file()
            or (candidate / ".git").exists()
            or (candidate / "scripts" / "agent_check.py").is_file()
        ):
            return candidate
    return anchor


def resolve_python_bin(repo_root: Path) -> Path:
    """Prefer `<repo>/.venv/bin/python`, falling back to `python3` on PATH."""
    venv_py = repo_root / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return venv_py
    which_py = shutil.which("python3")
    return Path(which_py) if which_py else Path("python3")


def _resolve_eng_guardrails_src(repo_root: Path) -> Path | None:
    candidate = repo_root / "eng_guardrails" / "src"
    return candidate if (candidate / "eng_guardrails").is_dir() else None


def build_target_command(
    subcommand: str,
    passthrough: list[str],
    *,
    repo_root: Path,
) -> tuple[list[str], Path]:
    """Resolve the target `eng_guardrails` module or host script command."""
    target, prefix_args = SUBCOMMAND_MODULES[subcommand]
    py_bin = resolve_python_bin(repo_root)
    if target.endswith(".py"):
        script_path = repo_root / target
        if not script_path.is_file():
            raise FileNotFoundError(f"Guardrail script not found for '{subcommand}': {script_path}")
        return [str(py_bin), str(script_path), *prefix_args, *passthrough], script_path
    src_dir = _resolve_eng_guardrails_src(repo_root)
    if src_dir is None:
        import importlib.util

        if importlib.util.find_spec("eng_guardrails.core") is None:
            raise FileNotFoundError(
                f"Guardrail package 'eng_guardrails' not found for '{subcommand}' in {repo_root}"
            )
    marker = (src_dir / "eng_guardrails") if src_dir else repo_root
    return [str(py_bin), "-m", target, *prefix_args, *passthrough], marker


def main(argv: list[str] | None = None) -> int:
    """Dispatch `eng_guardrails_cli.py <subcommand> [args...]` via `eng_guardrails`."""
    parser = argparse.ArgumentParser(
        description="CLI adapter dispatching bmod-eng-guardrails checks to eng_guardrails."
    )
    parser.add_argument("--repo-root", type=Path, default=None, help="Host repository root.")
    parser.add_argument(
        "--list",
        action="store_true",
        help="List supported guardrails subcommands and exit 0.",
    )
    parser.add_argument(
        "subcommand",
        nargs="?",
        choices=tuple(SUBCOMMAND_MODULES.keys()),
        help="Guardrail subcommand to dispatch.",
    )
    parser.add_argument(
        "args",
        nargs=argparse.REMAINDER,
        help="Arguments forwarded verbatim to the underlying guardrail module.",
    )
    parsed = parser.parse_args(argv)
    if parsed.list:
        for name, (target, prefix) in SUBCOMMAND_MODULES.items():
            extra = f" {' '.join(prefix)}" if prefix else ""
            print(f"{name}: {target}{extra}")
        return 0
    if not parsed.subcommand:
        parser.error("subcommand is required unless --list is passed")

    repo_root = (parsed.repo_root or resolve_repo_root()).resolve()
    passthrough = list(parsed.args)
    if passthrough and passthrough[0] == "--":
        passthrough = passthrough[1:]

    try:
        cmd, _ = build_target_command(parsed.subcommand, passthrough, repo_root=repo_root)
    except FileNotFoundError as exc:
        print(f"ERROR [eng-guardrails]: {exc}", file=sys.stderr)
        return 2

    env = dict(os.environ)
    pp_parts: list[str] = [str(repo_root)]
    src_dir = _resolve_eng_guardrails_src(repo_root)
    if src_dir is not None:
        pp_parts.insert(0, str(src_dir))
    existing_pp = env.get("PYTHONPATH", "")
    if existing_pp:
        pp_parts.append(existing_pp)
    env["PYTHONPATH"] = os.pathsep.join(pp_parts)
    proc = subprocess.run(cmd, cwd=repo_root, env=env, check=False)
    return int(proc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
