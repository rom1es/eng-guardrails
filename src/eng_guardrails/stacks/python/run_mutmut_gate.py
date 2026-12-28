#!/usr/bin/env python3
"""Fail-closed CLI wrapper around `mutmut`."""

from __future__ import annotations

from eng_guardrails.core.env import resolve_repo_root

_REPO_ROOT = resolve_repo_root()

from eng_guardrails.stacks.python.mutmut_gate import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
