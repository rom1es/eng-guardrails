"""Python stack adapter implementation."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from eng_guardrails.core.env import ToolchainEnv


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

    def autofix(
        self,
        env_info: ToolchainEnv,
        files: list[str],
        sub_env: dict[str, str],
    ) -> list[str]:
        from eng_guardrails.stacks.python.static_gates import autofix_touched_python

        return autofix_touched_python(env_info, files, sub_env)

    def build_diff_cover_patch(
        self,
        repo_root: Path,
        *,
        out_path: Path,
        base_rev: str | None = None,
    ) -> bool:
        from eng_guardrails.stacks.python.coverage_gate import build_diff_cover_patch

        return build_diff_cover_patch(repo_root, out_path=out_path, base_rev=base_rev)

    def prepare_coverage_env(
        self,
        repo_root: Path,
        base_env: dict[str, str],
    ) -> dict[str, str]:
        from eng_guardrails.stacks.python.coverage_gate import prepare_coverage_env

        return prepare_coverage_env(repo_root, base_env)

    def cleanup_coverage_artifacts(self, repo_root: Path) -> None:
        from eng_guardrails.stacks.python.coverage_gate import cleanup_coverage_artifacts

        cleanup_coverage_artifacts(repo_root)

    def resolve_impacted_integration_tests(
        self,
        repo_root: Path,
        *,
        base_rev: str | None = None,
    ) -> list[str]:
        from eng_guardrails.stacks.python.coverage_gate import resolve_impacted_pg18_tests

        return resolve_impacted_pg18_tests(repo_root, base_rev=base_rev)

    def resolve_branch_touched_files(
        self,
        repo_root: Path,
        *,
        base_rev: str | None = None,
    ) -> list[str]:
        from eng_guardrails.stacks.python.coverage_gate import _resolve_branch_touched_files

        return _resolve_branch_touched_files(repo_root, base_rev=base_rev)

    def resolve_packages(
        self,
        repo_root: Path,
        touched_files: list[str],
        *,
        force_all: bool = False,
        ts_filters: tuple[tuple[str, str], ...] | None = None,
    ) -> list[str]:
        return []

    def run_e2e_shards(self, env_info: ToolchainEnv, **kwargs: Any) -> Any:
        raise NotImplementedError("PythonStackAdapter does not implement run_e2e_shards")


__all__ = ["PythonStackAdapter"]
