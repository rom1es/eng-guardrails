"""Stack adapter protocol and lazy registry owned by `core` (DIP)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from eng_guardrails.core.env import ToolchainEnv


@runtime_checkable
class StackAdapter(Protocol):
    """Minimal contract implemented by language/framework stack adapters."""

    name: str

    def static(
        self,
        repo_root: Path,
        *,
        files: list[str] | None = None,
        **kwargs: Any,
    ) -> Any:
        """Run static analysis and contract checks for this stack."""
        ...

    def test(
        self,
        repo_root: Path,
        *,
        targets: list[str] | None = None,
        **kwargs: Any,
    ) -> Any:
        """Run targeted or full tests for this stack."""
        ...

    def coverage(
        self,
        repo_root: Path,
        *,
        coverage_xml: Path | None = None,
        base_rev: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """Evaluate coverage and risk-tiered branch thresholds."""
        ...

    def impact(
        self,
        repo_root: Path,
        *,
        files: list[str] | None = None,
        **kwargs: Any,
    ) -> Any:
        """Compute impacted test targets from changed files."""
        ...

    def autofix(
        self,
        env_info: ToolchainEnv,
        files: list[str],
        sub_env: dict[str, str],
    ) -> list[str]:
        """Run stack-specific safe autofixers on touched files and return modified paths."""
        ...

    def build_diff_cover_patch(
        self,
        repo_root: Path,
        *,
        out_path: Path,
        base_rev: str | None = None,
    ) -> bool:
        """Write unified diff patch for changed stack source files and return whether non-empty."""
        ...

    def prepare_coverage_env(
        self,
        repo_root: Path,
        base_env: dict[str, str],
    ) -> dict[str, str]:
        """Prepare subprocess environment variables/hooks for parallel coverage collection."""
        ...

    def cleanup_coverage_artifacts(self, repo_root: Path) -> None:
        """Remove temporary coverage data artifacts under `repo_root`."""
        ...

    def resolve_impacted_integration_tests(
        self,
        repo_root: Path,
        *,
        base_rev: str | None = None,
    ) -> list[str]:
        """Return impacted integration test targets relative to `base_rev`."""
        ...

    def resolve_branch_touched_files(
        self,
        repo_root: Path,
        *,
        base_rev: str | None = None,
    ) -> list[str]:
        """Return touched files across branch commits and worktree relative to `base_rev`."""
        ...

    def resolve_packages(
        self,
        repo_root: Path,
        touched_files: list[str],
        *,
        force_all: bool = False,
        ts_filters: tuple[tuple[str, str], ...] | None = None,
    ) -> list[str]:
        """Return workspace package names impacted by `touched_files`."""
        ...

    def run_e2e_shards(self, env_info: ToolchainEnv, **kwargs: Any) -> Any:
        """Execute sharded E2E test runs for this stack."""
        ...


_REGISTRY: dict[str, Callable[[], StackAdapter]] = {}


def register_stack_adapter(name: str, loader: Callable[[], StackAdapter]) -> None:
    """Register a lazy factory for a named `StackAdapter`."""
    _REGISTRY[name.strip().lower()] = loader


def available_stacks() -> tuple[str, ...]:
    """Return registered stack adapter names."""
    return tuple(_REGISTRY.keys())


def get_stack_adapter(name: str) -> StackAdapter:
    """Lazily instantiate a registered `StackAdapter` by name."""
    loader = _REGISTRY.get(name.strip().lower())
    if loader is None:
        raise KeyError(f"Unknown stack adapter {name!r}; expected one of {available_stacks()}")
    return loader()


__all__ = [
    "StackAdapter",
    "available_stacks",
    "get_stack_adapter",
    "register_stack_adapter",
]
