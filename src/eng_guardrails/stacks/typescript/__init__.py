"""TypeScript / Playwright stack adapter implementation."""

from __future__ import annotations

from pathlib import Path
from typing import Any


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


__all__ = ["TypeScriptStackAdapter"]
