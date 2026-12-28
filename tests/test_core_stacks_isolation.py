"""AST and runtime isolation tests ensuring `eng_guardrails.core` never imports `stacks`."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
CORE_DIR = PKG_ROOT / "src" / "eng_guardrails" / "core"


def test_core_has_zero_imports_from_stacks_ast() -> None:
    """Every module under `src/eng_guardrails/core/` must have zero `stacks` imports."""
    violations: list[str] = []
    for path in sorted(CORE_DIR.rglob("*.py")):
        rel = path.relative_to(PKG_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "eng_guardrails.stacks" or alias.name.startswith(
                        "eng_guardrails.stacks."
                    ):
                        violations.append(f"{rel}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level == 0 and (
                    mod == "eng_guardrails.stacks" or mod.startswith("eng_guardrails.stacks.")
                ):
                    violations.append(f"{rel}:{node.lineno}: from {mod} import ...")
                elif node.level >= 2 and (mod == "stacks" or mod.startswith("stacks.")):
                    dots = "." * node.level
                    violations.append(f"{rel}:{node.lineno}: from {dots}{mod} import ...")
    assert violations == [], "Direct core -> stacks imports found:\n" + "\n".join(violations)


def test_importing_all_refactored_core_modules_loads_zero_stacks() -> None:
    """Fresh Python importing refactored core orchestration modules must not load `stacks`."""
    code = (
        f"import sys; sys.path.insert(0, {str(PKG_ROOT / 'src')!r}); "
        "import eng_guardrails.core.agent_check, eng_guardrails.core.bounce, "
        "eng_guardrails.core.close_story_helpers, eng_guardrails.core.gate_runner, "
        "eng_guardrails.core.gitnexus_client, eng_guardrails.core.scout_pack, "
        "eng_guardrails.core.stages; "
        "loaded = sorted(m for m in sys.modules if m.startswith('eng_guardrails.stacks')); "
        "assert loaded == [], f'Unexpected stack imports: {loaded}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
