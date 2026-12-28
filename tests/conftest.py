"""Pytest configuration ensuring `eng_guardrails/src` and tests dir are importable."""

from __future__ import annotations

import sys
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
_PKG_SRC = _TESTS_DIR.parent / "src"

for _path in (str(_TESTS_DIR), str(_PKG_SRC)):
    if _path not in sys.path:
        sys.path.insert(0, _path)
