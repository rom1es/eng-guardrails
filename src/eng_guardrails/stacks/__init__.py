"""Stack adapter protocol and lazy registry re-export for multi-stack guardrails."""

from __future__ import annotations

from eng_guardrails.core.stack_adapter import (
    StackAdapter,
    available_stacks,
    get_stack_adapter,
    register_stack_adapter,
)

__all__ = [
    "StackAdapter",
    "available_stacks",
    "get_stack_adapter",
    "register_stack_adapter",
]
