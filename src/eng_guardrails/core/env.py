"""Tool-agnostic toolchain and PYTHONPATH resolution for repository worktrees."""

from __future__ import annotations

import os
import shutil
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

VENV_ENV_VAR = "ENG_GUARDRAILS_VENV"


@dataclass(frozen=True, slots=True)
class ToolchainEnv:
    """Resolved virtual environment, binaries, and PYTHONPATH for a repository root."""

    repo_root: Path
    venv_dir: Path
    python_bin: Path
    ruff_bin: Path
    mypy_bin: Path
    lint_imports_bin: Path
    pnpm_bin: str
    node_bin: str
    pythonpath: str
    test_env: dict[str, str] = field(default_factory=dict)

    def subprocess_env(self) -> dict[str, str]:
        """Return an environment mapping with worktree PYTHONPATH, venv PATH, and `test_env`."""
        env = dict(os.environ)
        merged: list[str] = []
        for raw in (self.pythonpath, env.get("PYTHONPATH", "")):
            for part in raw.split(os.pathsep):
                cleaned = part.strip()
                if cleaned and cleaned not in merged:
                    merged.append(cleaned)
        env["PYTHONPATH"] = os.pathsep.join(merged)
        venv_bin = str(self.venv_dir / "bin")
        current_path = env.get("PATH", "")
        env["PATH"] = f"{venv_bin}{os.pathsep}{current_path}" if current_path else venv_bin
        for key, value in self.test_env.items():
            env.setdefault(key, value)
        eng_src = self.repo_root / "eng_guardrails" / "src"
        if (eng_src / "eng_guardrails").is_dir():
            mp_parts = [p for p in env.get("MYPYPATH", "").split(os.pathsep) if p.strip()]
            eng_src_str = str(eng_src)
            if eng_src_str not in mp_parts:
                mp_parts.insert(0, eng_src_str)
                env["MYPYPATH"] = os.pathsep.join(mp_parts)
        return env


def resolve_repo_root(start: Path | None = None) -> Path:
    """Resolve git top-level root from `start` (or current working directory)."""
    anchor = (start or Path.cwd()).resolve()
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=anchor,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        return Path(proc.stdout.strip()).resolve()
    for candidate in (anchor, *anchor.parents):
        if (candidate / "pyproject.toml").is_file():
            return candidate
    return anchor


def load_pyproject_pythonpath(repo_root: Path) -> list[Path]:
    """Combine pytest, setuptools, and uv workspace source roots from `pyproject.toml`."""
    pyproject = repo_root / "pyproject.toml"
    if not pyproject.is_file():
        return [repo_root]
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    tool_tbl = data.get("tool", {})
    pytest_paths = tool_tbl.get("pytest", {}).get("ini_options", {}).get("pythonpath", [])
    setuptools_pkgs = tool_tbl.get("setuptools", {}).get("packages", {})
    setuptools_where = (
        setuptools_pkgs.get("find", {}).get("where", [])
        if isinstance(setuptools_pkgs, dict)
        else []
    )
    uv_members = tool_tbl.get("uv", {}).get("workspace", {}).get("members", [])

    candidates: list[Path] = []
    for entry in pytest_paths:
        candidates.append((repo_root / str(entry)).resolve())
    for entry in setuptools_where:
        candidates.append((repo_root / str(entry)).resolve())
    for member in uv_members:
        member_dir = repo_root / str(member)
        src_dir = member_dir / "src"
        if src_dir.is_dir():
            candidates.append(src_dir.resolve())
        elif member_dir.is_dir():
            candidates.append(member_dir.resolve())
    candidates.append(repo_root.resolve())

    resolved: list[Path] = []
    for target in candidates:
        if target not in resolved:
            resolved.append(target)
    return resolved


def resolve_venv_dir(repo_root: Path) -> Path:
    """Resolve `.venv` inside `repo_root` or via `ENG_GUARDRAILS_VENV` fallback."""
    local_venv = repo_root / ".venv"
    if (local_venv / "bin" / "python").exists():
        return local_venv
    env_override = os.environ.get(VENV_ENV_VAR, "").strip()
    if env_override:
        override_path = Path(env_override).expanduser()
        if (override_path / "bin" / "python").exists():
            return override_path
    raise RuntimeError(
        f"Unable to locate project virtualenv (expected `<repo>/.venv` or `{VENV_ENV_VAR}`)."
    )


def resolve_toolchain_env(repo_root: Path | None = None) -> ToolchainEnv:
    """Build a complete `ToolchainEnv` from repository configuration."""
    from eng_guardrails.core.guardrails_config import load_guardrails_config

    root = resolve_repo_root(repo_root)
    venv_dir = resolve_venv_dir(root)
    bin_dir = venv_dir / "bin"
    python_paths = load_pyproject_pythonpath(root)
    pkg_root = Path(__file__).resolve().parents[2]
    if pkg_root not in python_paths:
        python_paths.append(pkg_root)
    pythonpath = os.pathsep.join(str(p) for p in python_paths)
    cfg = load_guardrails_config(root)

    pnpm_bin = shutil.which("pnpm") or "pnpm"
    node_bin = shutil.which("node") or "node"

    return ToolchainEnv(
        repo_root=root,
        venv_dir=venv_dir,
        python_bin=bin_dir / "python",
        ruff_bin=bin_dir / "ruff",
        mypy_bin=bin_dir / "mypy",
        lint_imports_bin=bin_dir / "lint-imports",
        pnpm_bin=pnpm_bin,
        node_bin=node_bin,
        pythonpath=pythonpath,
        test_env=dict(cfg.test_env),
    )
