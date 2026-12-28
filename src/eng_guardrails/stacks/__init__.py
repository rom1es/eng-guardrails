"""Stack adapter protocol and lazy registry for multi-stack guardrails."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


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


def _load_python_adapter() -> StackAdapter:
    from eng_guardrails.stacks.python import PythonStackAdapter

    return PythonStackAdapter()


def _load_typescript_adapter() -> StackAdapter:
    from eng_guardrails.stacks.typescript import TypeScriptStackAdapter

    return TypeScriptStackAdapter()


_REGISTRY: dict[str, Callable[[], StackAdapter]] = {
    "python": _load_python_adapter,
    "typescript": _load_typescript_adapter,
}


def available_stacks() -> tuple[str, ...]:
    """Return registered stack adapter names."""
    return tuple(_REGISTRY.keys())


def get_stack_adapter(name: str) -> StackAdapter:
    """Lazily instantiate a registered `StackAdapter` by name."""
    loader = _REGISTRY.get(name.strip().lower())
    if loader is None:
        raise KeyError(f"Unknown stack adapter {name!r}; expected one of {available_stacks()}")
    return loader()


__all__ = ["StackAdapter", "available_stacks", "get_stack_adapter"]
