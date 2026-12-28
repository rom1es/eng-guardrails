"""Local IDE skills and BMAD v7.2 override materializer (`eng-sync`)."""

from __future__ import annotations

import argparse
import importlib.resources
import json
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from eng_guardrails.core.bmad_render import (
    DEFAULT_UVX_CLI_PREFIX,
    render_bmad_bundle,
    render_project_skill_md,
)
from eng_guardrails.core.env import resolve_repo_root
from eng_guardrails.core.guardrails_config import load_guardrails_config

MANIFEST_REL = Path(".agent_check/ide_sync_manifest.json")
IDE_SKILL_DIRS: dict[str, str] = {
    "antigravity": ".agents/skills",
    "claude": ".claude/skills",
    "cursor": ".cursor/skills",
}
OVERRIDE_SKILLS: tuple[str, ...] = (
    "bmad-build",
    "bmad-build-auto",
    "bmad-agent-dev",
    "bmad-code-review",
    "bmad-review",
)
SKIP_COPY_NAMES = frozenset({"__pycache__"})


def resolve_bundled_dir(pkg_subdir: str, repo_fallback_name: str) -> Path:
    """Resolve packaged skills/bmad dir from wheel resources or editable checkout root."""
    try:
        res = importlib.resources.files("eng_guardrails").joinpath(pkg_subdir)
        candidate = Path(str(res))
        if candidate.is_dir():
            return candidate
    except (ModuleNotFoundError, TypeError, ValueError):
        pass
    fallback = Path(__file__).resolve().parents[3] / repo_fallback_name
    if fallback.is_dir():
        return fallback
    raise FileNotFoundError(
        f"Bundled asset directory not found ({pkg_subdir!r} / {repo_fallback_name!r})"
    )


def _iter_tree_files(root: Path) -> list[tuple[str, bytes]]:
    items: list[tuple[str, bytes]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_COPY_NAMES for part in path.parts) or path.suffix in {".pyc", ".pyo"}:
            continue
        if path.name == "__init__.py" and path.parent == root:
            continue
        items.append((path.relative_to(root).as_posix(), path.read_bytes()))
    return items


def _resolve_ide_roots(ide: str) -> list[str]:
    if ide == "all":
        return list(IDE_SKILL_DIRS.values())
    return [IDE_SKILL_DIRS[ide]]


def check_unignored_targets(repo_root: Path, target_dirs: Sequence[str]) -> list[str]:
    """Return target directories that are NOT gitignored in `repo_root`."""
    if not (repo_root / ".git").exists():
        return []
    unignored: list[str] = []
    for rel_dir in target_dirs:
        probe = f"{rel_dir.rstrip('/')}/.eng-sync-probe"
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "check-ignore", "-q", "--", probe],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 1:
            unignored.append(rel_dir)
    return unignored


def build_sync_plan(
    repo_root: Path,
    *,
    ide: str = "antigravity",
    include_bmad: bool = False,
    cli_mode: str = "path",
    cli_prefix: str | None = None,
    config_path: Path | None = None,
    skills_dir: Path | None = None,
    bmad_dir: Path | None = None,
) -> dict[str, bytes]:
    """Compute the full `{repo_rel_posix_path: content_bytes}` materialization plan."""
    cfg = load_guardrails_config(repo_root, config_path=config_path)
    src_skills = skills_dir or resolve_bundled_dir("_bundled_skills", "skills")
    src_bmad = bmad_dir or resolve_bundled_dir("_bundled_bmad", "bmad-module")

    effective_prefix = (
        cli_prefix.strip()
        if cli_prefix is not None
        else (
            DEFAULT_UVX_CLI_PREFIX
            if cli_mode == "uvx"
            else (cfg.ide.cli_prefix.strip() if cfg.ide.cli_prefix else "")
        )
    )

    plan: dict[str, bytes] = {}
    ide_roots = _resolve_ide_roots(ide)
    for ide_root in ide_roots:
        for skill_path in sorted(p for p in src_skills.iterdir() if p.is_dir()):
            if skill_path.name in SKIP_COPY_NAMES:
                continue
            for rel, data in _iter_tree_files(skill_path):
                plan[f"{ide_root}/{skill_path.name}/{rel}"] = data
        for spec in cfg.ide.project_skills:
            plan[f"{ide_root}/{spec.name}/SKILL.md"] = render_project_skill_md(spec).encode("utf-8")

    if include_bmad:
        for rel, data in _iter_tree_files(src_bmad):
            if rel.startswith("templates/"):
                continue
            plan[f"{ide_roots[0]}/bmod-eng-guardrails/{rel}"] = data
        templates_dir = src_bmad / "templates"
        rendered = render_bmad_bundle(cfg, templates_dir, cli_prefix=effective_prefix)
        for rel, text in rendered.items():
            plan[f"_bmad/custom/{rel}"] = text.encode("utf-8")
    return plan


def _load_manifest(repo_root: Path) -> list[str]:
    mpath = repo_root / MANIFEST_REL
    if not mpath.is_file():
        return []
    try:
        data = json.loads(mpath.read_text(encoding="utf-8"))
        files = data.get("files", [])
        return [str(x) for x in files if isinstance(x, str)]
    except (OSError, json.JSONDecodeError):
        return []


def _save_manifest(repo_root: Path, files: Sequence[str]) -> None:
    mpath = repo_root / MANIFEST_REL
    mpath.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "files": sorted(set(files))}
    mpath.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _prune_empty_dirs(path: Path, stop_root: Path) -> None:
    cur = path.parent
    while cur != stop_root and cur.is_dir():
        try:
            if any(cur.iterdir()):
                break
            cur.rmdir()
        except OSError:
            break
        cur = cur.parent


def _validate_bmad_overrides(repo_root: Path, skills_root: str) -> list[str]:
    resolver = repo_root / "_bmad" / "scripts" / "resolve_customization.py"
    if not resolver.is_file():
        return []
    py_bin = repo_root / ".venv" / "bin" / "python"
    interp = str(py_bin) if py_bin.is_file() else (shutil.which("python3") or "python3")
    errors: list[str] = []
    for skill_name in OVERRIDE_SKILLS:
        skill_dir = repo_root / skills_root / skill_name
        if not skill_dir.is_dir():
            continue
        proc = subprocess.run(
            [
                interp,
                str(resolver),
                "--skill",
                str(skill_dir),
                "--project-root",
                str(repo_root),
                "--check",
            ],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()[:200]
            errors.append(f"{skill_name}: {detail}")
    return errors


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="eng-sync",
        description="Materialize eng-guardrails skills and rendered BMAD v7.2 overrides locally.",
    )
    p.add_argument("--root", type=Path, default=None, help="Target repository root.")
    p.add_argument("--config", type=Path, default=None, help="Explicit `.guardrails.toml` path.")
    p.add_argument(
        "--ide",
        choices=(*IDE_SKILL_DIRS.keys(), "all"),
        default="antigravity",
        help="Target IDE skill directory layout (default: antigravity).",
    )
    p.add_argument(
        "--bmad",
        action="store_true",
        help="Sync `bmod-eng-guardrails` and render `_bmad/custom/*` overrides.",
    )
    p.add_argument(
        "--cli-mode",
        choices=("path", "uvx"),
        default="path",
        help="Default CLI invocation style in rendered overrides (default: path).",
    )
    p.add_argument("--cli-prefix", default=None, help="Explicit CLI prefix override.")
    p.add_argument(
        "--allow-tracked",
        action="store_true",
        help="Allow writing into unignored git directories (emits warning).",
    )
    p.add_argument("--check", action="store_true", help="Exit 1 on missing or drifted files.")
    p.add_argument("--clean", action="store_true", help="Remove only manifest-owned files.")
    return p


def run_sync(
    repo_root: Path,
    *,
    ide: str = "antigravity",
    include_bmad: bool = False,
    cli_mode: str = "path",
    cli_prefix: str | None = None,
    config_path: Path | None = None,
    allow_tracked: bool = False,
    check: bool = False,
    clean: bool = False,
    skills_dir: Path | None = None,
    bmad_dir: Path | None = None,
) -> int:
    """Execute sync, drift check, or manifest-scoped clean."""
    root = repo_root.resolve()
    if clean:
        owned = _load_manifest(root)
        removed = 0
        for rel in owned:
            target = root / rel
            if target.is_file() or target.is_symlink():
                target.unlink()
                _prune_empty_dirs(target, root)
                removed += 1
        mpath = root / MANIFEST_REL
        if mpath.is_file():
            mpath.unlink()
        print(f"PASS [eng-sync]: removed {removed} managed file(s)")
        return 0

    plan = build_sync_plan(
        root,
        ide=ide,
        include_bmad=include_bmad,
        cli_mode=cli_mode,
        cli_prefix=cli_prefix,
        config_path=config_path,
        skills_dir=skills_dir,
        bmad_dir=bmad_dir,
    )
    if check:
        drifted = [
            rel
            for rel, expected in sorted(plan.items())
            if not (root / rel).is_file() or (root / rel).read_bytes() != expected
        ]
        if drifted:
            for rel in drifted:
                print(f"DRIFT [eng-sync]: {rel}", file=sys.stderr)
            return 1
        print(f"PASS [eng-sync]: {len(plan)} file(s) up to date")
        return 0

    target_dirs = _resolve_ide_roots(ide) + (["_bmad/custom"] if include_bmad else [])
    unignored = check_unignored_targets(root, target_dirs)
    if unignored:
        hint = ", ".join(f"{d.split('/')[0]}/" for d in unignored)
        if not allow_tracked:
            print(
                f"FAIL [eng-sync]: target(s) not gitignored: {', '.join(unignored)}. "
                f"Add {hint} to .gitignore or pass --allow-tracked.",
                file=sys.stderr,
            )
            return 1
        print(f"WARN [eng-sync]: target(s) not gitignored: {', '.join(unignored)}")

    prev_owned = set(_load_manifest(root))
    for stale in sorted(prev_owned - set(plan.keys())):
        target = root / stale
        if target.is_file() or target.is_symlink():
            target.unlink()
            _prune_empty_dirs(target, root)

    for rel, content in sorted(plan.items()):
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
    _save_manifest(root, sorted(plan.keys()))

    if include_bmad:
        errors = _validate_bmad_overrides(root, _resolve_ide_roots(ide)[0])
        if errors:
            for err in errors:
                print(f"FAIL [eng-sync]: BMAD check failed for {err}", file=sys.stderr)
            return 1
    print(f"PASS [eng-sync]: synced {len(plan)} file(s) to {root}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `eng-sync`."""
    args = _build_parser().parse_args(argv)
    repo_root = (args.root or resolve_repo_root()).resolve()
    try:
        return run_sync(
            repo_root,
            ide=args.ide,
            include_bmad=bool(args.bmad),
            cli_mode=args.cli_mode,
            cli_prefix=args.cli_prefix,
            config_path=args.config,
            allow_tracked=bool(args.allow_tracked),
            check=bool(args.check),
            clean=bool(args.clean),
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"FAIL [eng-sync]: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
