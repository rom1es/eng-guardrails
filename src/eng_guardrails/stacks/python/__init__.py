"""Python stack adapter implementation."""

from __future__ import annotations

from pathlib import Path
from typing import Any


class PythonStackAdapter:
    """StackAdapter delegating Python checks to `eng_guardrails.stacks.python`."""

    name = "python"

    def static(
        self,
        repo_root: Path,
        *,
        files: list[str] | None = None,
        **kwargs: Any,
    ) -> Any:
        from eng_guardrails.core.env import resolve_toolchain_env
        from eng_guardrails.stacks.python.static_gates import build_static_gates

        env = kwargs.get("env") or resolve_toolchain_env(repo_root)
        return build_static_gates(
            env,
            touched_files=files or [],
            no_skip=bool(kwargs.get("no_skip", False)),
        )

    def test(
        self,
        repo_root: Path,
        *,
        targets: list[str] | None = None,
        **kwargs: Any,
    ) -> Any:
        from eng_guardrails.core.env import resolve_toolchain_env

        env = kwargs.get("env") or resolve_toolchain_env(repo_root)
        return [str(env.python_bin), "-m", "pytest", *(targets or ["tests/unit"])]

    def coverage(
        self,
        repo_root: Path,
        *,
        coverage_xml: Path | None = None,
        base_rev: str | None = None,
        **kwargs: Any,
    ) -> Any:
        from eng_guardrails.core.env import resolve_toolchain_env
        from eng_guardrails.core.runner_exec import run_cmd
        from eng_guardrails.stacks.python.coverage_gate import run_combined_diff_cover

        env = kwargs.get("env") or resolve_toolchain_env(repo_root)
        run_cmd_fn = kwargs.get("run_cmd_fn") or run_cmd
        cov_env = kwargs.get("cov_env") or env.subprocess_env()
        return run_combined_diff_cover(
            env,
            run_cmd_fn=run_cmd_fn,
            cov_env=cov_env,
            guardrails=kwargs.get("guardrails"),
            base_rev=base_rev,
        )

    def impact(
        self,
        repo_root: Path,
        *,
        files: list[str] | None = None,
        **kwargs: Any,
    ) -> Any:
        from eng_guardrails.stacks.python.impact import select_impacted_targets

        return select_impacted_targets(repo_root, touched_files=files or [], **kwargs)


__all__ = ["PythonStackAdapter"]
