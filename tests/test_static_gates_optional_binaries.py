"""Unit tests for optional binary and import-linter config gating in `static_gates`."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from eng_guardrails.core.env import ToolchainEnv
from eng_guardrails.stacks.python.static_gates import (
    _has_importlinter_config,
    autofix_touched_python,
    build_static_gates,
)


def _make_env(repo: Path, *, present: tuple[str, ...] = ()) -> ToolchainEnv:
    bin_dir = repo / ".venv" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for name in present:
        exe = bin_dir / name
        exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    return ToolchainEnv(
        repo_root=repo,
        venv_dir=repo / ".venv",
        python_bin=Path(sys.executable),
        ruff_bin=bin_dir / "ruff",
        mypy_bin=bin_dir / "mypy",
        lint_imports_bin=bin_dir / "lint-imports",
        pnpm_bin="pnpm",
        node_bin="node",
        pythonpath=str(repo),
    )


def test_missing_ruff_skips_checks_and_autofix_without_filenotfound(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Missing `ruff` emits clean WARN skips in both `build_static_gates` and autofix."""
    py_file = tmp_path / "src" / "app.py"
    py_file.parent.mkdir(parents=True)
    py_file.write_text("x=1\n", encoding="utf-8")
    env_info = _make_env(tmp_path, present=())

    gates, warnings = build_static_gates(env_info, touched_files=["src/app.py"], no_skip=False)
    gate_names = [name for name, _ in gates]
    assert "ruff-check" not in gate_names
    assert "ruff-format" not in gate_names
    assert any(
        w.startswith("WARN [static]:") and "ruff" in w and "absent; skipping" in w for w in warnings
    )

    with patch("eng_guardrails.stacks.python.static_gates.run_cmd") as mocked_run:
        changed = autofix_touched_python(env_info, ["src/app.py"], {})
    assert changed == []
    mocked_run.assert_not_called()
    out = capsys.readouterr().out
    assert "WARN [static]:" in out and "ruff" in out and "absent; skipping ruff autofix" in out


def test_missing_mypy_warns_and_skips_when_targets_present(tmp_path: Path) -> None:
    """Missing `mypy` emits WARN and skips mypy even when Python package targets are touched."""
    (tmp_path / ".guardrails.toml").write_text(
        '[workspace]\npython_pkg_roots = ["src"]\n', encoding="utf-8"
    )
    py_file = tmp_path / "src" / "mod.py"
    py_file.parent.mkdir(parents=True)
    py_file.write_text("VALUE = 1\n", encoding="utf-8")
    env_info = _make_env(tmp_path, present=("ruff",))

    gates, warnings = build_static_gates(env_info, touched_files=["src/mod.py"], no_skip=False)
    assert all(name != "mypy" for name, _ in gates)
    assert any(
        w.startswith("WARN [static]:") and "mypy" in w and "absent; skipping mypy" in w
        for w in warnings
    )


def test_lint_imports_requires_both_binary_and_config(tmp_path: Path) -> None:
    """`lint-imports` runs iff both binary exists and import-linter config is present."""
    # 1. Binary present, no config -> skip with WARN
    repo_no_cfg = tmp_path / "no_cfg"
    env_no_cfg = _make_env(repo_no_cfg, present=("ruff", "lint-imports"))
    assert _has_importlinter_config(repo_no_cfg) is False
    gates, warnings = build_static_gates(env_no_cfg, touched_files=[], no_skip=False)
    assert all(name != "lint-imports" for name, _ in gates)
    assert any("import-linter config absent; skipping lint-imports" in w for w in warnings)

    # 2. Config in pyproject.toml, binary absent -> skip with WARN
    repo_no_bin = tmp_path / "no_bin"
    env_no_bin = _make_env(repo_no_bin, present=("ruff",))
    (repo_no_bin / "pyproject.toml").write_text("[tool.importlinter]\n", encoding="utf-8")
    assert _has_importlinter_config(repo_no_bin) is True
    gates, warnings = build_static_gates(env_no_bin, touched_files=[], no_skip=False)
    assert all(name != "lint-imports" for name, _ in gates)
    assert any("lint-imports absent; skipping lint-imports" in w for w in warnings)

    # 3. Config in pyproject.toml AND binary present -> scheduled, no warning
    repo_pyproj = tmp_path / "pyproj"
    env_pyproj = _make_env(repo_pyproj, present=("ruff", "lint-imports"))
    (repo_pyproj / "pyproject.toml").write_text("[tool.importlinter]\n", encoding="utf-8")
    gates, warnings = build_static_gates(env_pyproj, touched_files=[], no_skip=False)
    assert any(name == "lint-imports" for name, _ in gates)
    assert all("lint-imports" not in w for w in warnings)

    # 4. Config in .importlinter AND binary present -> scheduled, no warning
    repo_dot = tmp_path / "dot"
    env_dot = _make_env(repo_dot, present=("ruff", "lint-imports"))
    (repo_dot / ".importlinter").write_text("[importlinter]\n", encoding="utf-8")
    assert _has_importlinter_config(repo_dot) is True
    gates, warnings = build_static_gates(env_dot, touched_files=[], no_skip=False)
    assert any(name == "lint-imports" for name, _ in gates)
    assert all("lint-imports" not in w for w in warnings)

    # 5. Corrupt pyproject.toml fails open to False with WARN
    repo_bad = tmp_path / "bad_toml"
    env_bad = _make_env(repo_bad, present=("ruff", "lint-imports"))
    (repo_bad / "pyproject.toml").write_text("[tool.importlinter\nbroken", encoding="utf-8")
    assert _has_importlinter_config(repo_bad) is False
    gates, warnings = build_static_gates(env_bad, touched_files=[], no_skip=False)
    assert all(name != "lint-imports" for name, _ in gates)
    assert any("import-linter config absent; skipping lint-imports" in w for w in warnings)
