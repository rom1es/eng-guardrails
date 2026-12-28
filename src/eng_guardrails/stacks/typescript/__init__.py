"""TypeScript / Playwright stack adapter implementation."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from eng_guardrails.core.env import ToolchainEnv


class TypeScriptStackAdapter:
    """StackAdapter delegating TypeScript/Playwright checks to `stacks.typescript`."""

    name = "typescript"

    def static(
        self,
        repo_root: Path,
        *,
        files: list[str] | None = None,
        **kwargs: Any,
    ) -> Any:
        from eng_guardrails.core.env import resolve_toolchain_env

        env = kwargs.get("env") or resolve_toolchain_env(repo_root)
        return [env.pnpm_bin, "typecheck"]

    def test(
        self,
        repo_root: Path,
        *,
        targets: list[str] | None = None,
        **kwargs: Any,
    ) -> Any:
        from eng_guardrails.core.env import resolve_toolchain_env

        env = kwargs.get("env") or resolve_toolchain_env(repo_root)
        cmd = [env.pnpm_bin, "test"]
        if targets:
            cmd.extend(targets)
        return cmd

    def coverage(
        self,
        repo_root: Path,
        *,
        coverage_xml: Path | None = None,
        base_rev: str | None = None,
        **kwargs: Any,
    ) -> Any:
        return {"status": "delegated", "coverage_xml": str(coverage_xml) if coverage_xml else None}

    def impact(
        self,
        repo_root: Path,
        *,
        files: list[str] | None = None,
        **kwargs: Any,
    ) -> Any:
        return [f for f in (files or []) if f.endswith((".ts", ".tsx", ".mjs", ".js"))]

    def autofix(
        self,
        env_info: ToolchainEnv,
        files: list[str],
        sub_env: dict[str, str],
    ) -> list[str]:
        return []

    def build_diff_cover_patch(
        self,
        repo_root: Path,
        *,
        out_path: Path,
        base_rev: str | None = None,
    ) -> bool:
        return False

    def prepare_coverage_env(
        self,
        repo_root: Path,
        base_env: dict[str, str],
    ) -> dict[str, str]:
        return dict(base_env)

    def cleanup_coverage_artifacts(self, repo_root: Path) -> None:
        return None

    def resolve_impacted_integration_tests(
        self,
        repo_root: Path,
        *,
        base_rev: str | None = None,
    ) -> list[str]:
        return []

    def resolve_branch_touched_files(
        self,
        repo_root: Path,
        *,
        base_rev: str | None = None,
    ) -> list[str]:
        return []

    def resolve_packages(
        self,
        repo_root: Path,
        touched_files: list[str],
        *,
        force_all: bool = False,
        ts_filters: tuple[tuple[str, str], ...] | None = None,
    ) -> list[str]:
        from eng_guardrails.stacks.python.static_gates import resolve_ts_packages

        return resolve_ts_packages(
            repo_root, touched_files, force_all=force_all, ts_filters=ts_filters
        )

    def run_e2e_shards(self, env_info: ToolchainEnv, **kwargs: Any) -> Any:
        from eng_guardrails.stacks.typescript.playwright_shards import run_playwright_shards

        return run_playwright_shards(env_info, **kwargs)


__all__ = ["TypeScriptStackAdapter"]
