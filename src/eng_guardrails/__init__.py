"""Isolated, uvx-ready engineering guardrails package."""

from __future__ import annotations

from eng_guardrails.core.stack_adapter import StackAdapter, register_stack_adapter


def _load_python_adapter() -> StackAdapter:
    from eng_guardrails.stacks.python import PythonStackAdapter

    return PythonStackAdapter()


def _load_typescript_adapter() -> StackAdapter:
    from eng_guardrails.stacks.typescript import TypeScriptStackAdapter

    return TypeScriptStackAdapter()


register_stack_adapter("python", _load_python_adapter)
register_stack_adapter("typescript", _load_typescript_adapter)

__version__ = "0.2.0"
__all__ = ["__version__"]
