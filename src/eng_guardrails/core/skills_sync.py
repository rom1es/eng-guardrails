"""Sync bundled `eng-guardrails` agent skills into consumer repositories."""

from __future__ import annotations

import argparse
import hashlib
import importlib.resources
import json
import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eng_guardrails.core.env import resolve_repo_root

SKILLS_DEST_REL = Path(".agents") / "skills"
MANIFEST_NAME = ".eng-guardrails-skills.json"
MANIFEST_VERSION = 1
BUNDLED_SUBPKG = "_bundled_skills"
SKIP_NAMES = frozenset({"__pycache__"})
SKIP_SUFFIXES = frozenset({".pyc", ".pyo"})


@dataclass(frozen=True, slots=True)
class SyncResult:
    """Result summary for copy, symlink, or check operations."""

    mode: str
    target_root: Path
    skills: tuple[str, ...]
    files_written: int = 0
    symlinks_created: int = 0
    drifts: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """Return True when no drift entries were recorded."""
        return len(self.drifts) == 0


def resolve_bundled_skills_dir() -> Path:
    """Resolve packaged skills directory from wheel resources or editable checkout."""
    candidates = ((f"eng_guardrails.{BUNDLED_SUBPKG}", None), ("eng_guardrails", BUNDLED_SUBPKG))
    for pkg, sub in candidates:
        try:
            res = importlib.resources.files(pkg)
            candidate = Path(str(res.joinpath(sub) if sub is not None else res))
            if candidate.is_dir():
                return candidate
        except (ModuleNotFoundError, TypeError, ValueError):
            continue
    fallback = Path(__file__).resolve().parents[3] / "skills"
    if fallback.is_dir():
        return fallback
    raise FileNotFoundError("Bundled skills directory not found.")


def discover_bundled_skills(skills_root: Path) -> dict[str, Path]:
    """Return sorted `{skill_name: skill_dir}` for bundled skills containing `SKILL.md`."""
    return {
        p.name: p
        for p in sorted(skills_root.iterdir())
        if p.is_dir() and p.name not in SKIP_NAMES and (p / "SKILL.md").is_file()
    }


def collect_skill_files(skill_dir: Path) -> dict[str, bytes]:
    """Collect sorted `{rel_posix: bytes}` under a skill directory."""
    return {
        p.relative_to(skill_dir).as_posix(): p.read_bytes()
        for p in sorted(skill_dir.rglob("*"))
        if p.is_file()
        and not any(part in SKIP_NAMES for part in p.parts)
        and p.suffix not in SKIP_SUFFIXES
        and not (p.name == "__init__.py" and p.parent == skill_dir)
    }


def sha256_bytes(data: bytes) -> str:
    """Return lowercase hexadecimal SHA-256 digest of `data`."""
    return hashlib.sha256(data).hexdigest()


def parse_skills_filter(raw_values: Sequence[str] | None) -> list[str] | None:
    """Parse comma-separated and/or repeated `--skills` values."""
    if not raw_values:
        return None
    parsed: list[str] = []
    for raw in raw_values:
        for item in raw.split(","):
            name = item.strip()
            if name and name not in parsed:
                parsed.append(name)
    return parsed or None


def _select_skills(available: dict[str, Path], requested: Sequence[str] | None) -> list[str]:
    if not requested:
        return sorted(available)
    unknown = sorted(set(requested) - set(available))
    if unknown:
        avail = ", ".join(sorted(available))
        raise ValueError(f"Unknown skill(s): {', '.join(unknown)}. Available skills: {avail}")
    return sorted(set(requested))


def _load_manifest(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("files"), dict) else None


def _manifest_files(manifest: dict[str, Any] | None) -> dict[str, str]:
    raw = manifest.get("files") if manifest is not None else None
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)}


def _exists_or_link(path: Path) -> bool:
    return path.exists() or path.is_symlink()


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


def _write_manifest(
    dest_root: Path,
    *,
    mode: str,
    selected: Sequence[str],
    updated_files: dict[str, str],
    prev_manifest: dict[str, Any] | None,
) -> None:
    selected_set = set(selected)
    merged_files: dict[str, str] = {}
    merged_skills: set[str] = set(selected_set)
    for key, digest in _manifest_files(prev_manifest).items():
        owner = key.split("/", 1)[0] if "/" in key else ""
        if owner and owner not in selected_set and _exists_or_link(dest_root / owner):
            merged_files[key] = digest
            merged_skills.add(owner)
    raw_skills = prev_manifest.get("skills") if prev_manifest is not None else None
    if isinstance(raw_skills, list):
        for s in raw_skills:
            if isinstance(s, str) and s not in selected_set and _exists_or_link(dest_root / s):
                merged_skills.add(s)
    merged_files.update(updated_files)
    payload = {
        "version": MANIFEST_VERSION,
        "mode": mode,
        "skills": sorted(merged_skills),
        "files": dict(sorted(merged_files.items())),
    }
    (dest_root / MANIFEST_NAME).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def sync_skills_copy(
    target_root: Path,
    *,
    skills: Sequence[str] | None = None,
    source_dir: Path | None = None,
) -> SyncResult:
    """Copy managed bundled skills into `<target>/.agents/skills/` and write SHA-256 manifest."""
    root = target_root.resolve()
    available = discover_bundled_skills(source_dir or resolve_bundled_skills_dir())
    selected = _select_skills(available, skills)
    dest_root = root / SKILLS_DEST_REL
    dest_root.mkdir(parents=True, exist_ok=True)
    prev_manifest = _load_manifest(dest_root / MANIFEST_NAME)
    prev_files = _manifest_files(prev_manifest)
    updated_files: dict[str, str] = {}
    files_written = 0
    for skill_name in selected:
        skill_dest = dest_root / skill_name
        if skill_dest.is_symlink() or skill_dest.is_file():
            skill_dest.unlink()
        skill_dest.mkdir(parents=True, exist_ok=True)
        expected_keys: set[str] = set()
        for rel, data in collect_skill_files(available[skill_name]).items():
            key = f"{skill_name}/{rel}"
            expected_keys.add(key)
            dest_file = skill_dest / rel
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            dest_file.write_bytes(data)
            updated_files[key] = sha256_bytes(data)
            files_written += 1
        prefix = f"{skill_name}/"
        for prev_key in sorted(prev_files):
            if prev_key.startswith(prefix) and prev_key not in expected_keys:
                stale = skill_dest / prev_key[len(prefix) :]
                if stale.is_file() or stale.is_symlink():
                    stale.unlink()
                    _prune_empty_dirs(stale, dest_root)
    _write_manifest(
        dest_root,
        mode="copy",
        selected=selected,
        updated_files=updated_files,
        prev_manifest=prev_manifest,
    )
    return SyncResult("copy", root, tuple(selected), files_written=files_written)


def sync_skills_symlink(
    target_root: Path,
    *,
    skills: Sequence[str] | None = None,
    source_dir: Path | None = None,
) -> SyncResult:
    """Create resolved symlinks from `<target>/.agents/skills/<skill>` to bundled skills."""
    root = target_root.resolve()
    available = discover_bundled_skills(source_dir or resolve_bundled_skills_dir())
    selected = _select_skills(available, skills)
    dest_root = root / SKILLS_DEST_REL
    dest_root.mkdir(parents=True, exist_ok=True)
    prev_manifest = _load_manifest(dest_root / MANIFEST_NAME)
    updated_files: dict[str, str] = {}
    for skill_name in selected:
        src_skill = available[skill_name].resolve()
        skill_dest = dest_root / skill_name
        if skill_dest.is_symlink() or skill_dest.is_file():
            skill_dest.unlink()
        elif skill_dest.is_dir():
            shutil.rmtree(skill_dest)
        skill_dest.symlink_to(src_skill, target_is_directory=True)
        for rel, data in collect_skill_files(src_skill).items():
            updated_files[f"{skill_name}/{rel}"] = sha256_bytes(data)
    _write_manifest(
        dest_root,
        mode="symlink",
        selected=selected,
        updated_files=updated_files,
        prev_manifest=prev_manifest,
    )
    return SyncResult("symlink", root, tuple(selected), symlinks_created=len(selected))


def _check_skill(
    dest_root: Path,
    skill_name: str,
    src_skill: Path,
    has_manifest: bool,
    manifest_files: dict[str, str],
) -> list[str]:
    drifts: list[str] = []
    bundled = collect_skill_files(src_skill)
    expected_keys = {f"{skill_name}/{rel}" for rel in bundled}
    skill_dest = dest_root / skill_name
    if skill_dest.is_symlink():
        if not skill_dest.exists():
            drifts.append(f"BROKEN_SYMLINK: {skill_name}")
        elif skill_dest.resolve() != src_skill:
            drifts.append(f"SYMLINK_DRIFT: {skill_name} -> {skill_dest.resolve()}")
        if has_manifest:
            for rel, data in bundled.items():
                key = f"{skill_name}/{rel}"
                if manifest_files.get(key) != sha256_bytes(data):
                    drifts.append(f"MANIFEST_DRIFT: {key}")
    elif not skill_dest.exists():
        drifts.extend(f"MISSING: {skill_name}/{rel}" for rel in bundled)
    elif not skill_dest.is_dir():
        drifts.append(f"MODIFIED: {skill_name}")
    else:
        for rel, data in bundled.items():
            key = f"{skill_name}/{rel}"
            digest = sha256_bytes(data)
            dest_file = skill_dest / rel
            if not dest_file.is_file():
                drifts.append(f"MISSING: {key}")
            elif sha256_bytes(dest_file.read_bytes()) != digest:
                drifts.append(f"MODIFIED: {key}")
            if has_manifest and manifest_files.get(key) != digest:
                drifts.append(f"MANIFEST_DRIFT: {key}")
    if has_manifest:
        prefix = f"{skill_name}/"
        drifts.extend(
            f"STALE: {k}"
            for k in sorted(manifest_files)
            if k.startswith(prefix) and k not in expected_keys
        )
    return drifts


def check_skills_sync(
    target_root: Path,
    *,
    skills: Sequence[str] | None = None,
    source_dir: Path | None = None,
) -> SyncResult:
    """Read-only drift check comparing `<target>/.agents/skills/` against bundled skills."""
    root = target_root.resolve()
    available = discover_bundled_skills(source_dir or resolve_bundled_skills_dir())
    selected = _select_skills(available, skills)
    dest_root = root / SKILLS_DEST_REL
    manifest_path = dest_root / MANIFEST_NAME
    drifts: list[str] = []
    manifest: dict[str, Any] | None = None
    if not manifest_path.is_file():
        drifts.append(f"MISSING_MANIFEST: {SKILLS_DEST_REL.as_posix()}/{MANIFEST_NAME}")
    elif (manifest := _load_manifest(manifest_path)) is None:
        drifts.append(f"INVALID_MANIFEST: {SKILLS_DEST_REL.as_posix()}/{MANIFEST_NAME}")
    manifest_files = _manifest_files(manifest)
    for skill_name in selected:
        drifts.extend(
            _check_skill(
                dest_root,
                skill_name,
                available[skill_name].resolve(),
                manifest is not None,
                manifest_files,
            )
        )
    return SyncResult("check", root, tuple(selected), drifts=tuple(drifts))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eng-skills",
        description="Sync bundled eng-guardrails agent skills into a consumer repository.",
    )
    parser.add_argument("target_dir", nargs="?", type=Path, default=None, help="Target repo dir.")
    parser.add_argument("--target", "--root", dest="target", type=Path, default=None)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--copy", action="store_true", help="Copy skills + manifest (default).")
    mode.add_argument("--symlink", action="store_true", help="Symlink skills to package.")
    mode.add_argument("--check", action="store_true", help="Read-only drift check.")
    parser.add_argument("--skills", action="append", default=None, help="Comma-separated subset.")
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `eng-skills` / `eng-check sync-skills`."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.target_dir is not None and args.target is not None:
        parser.error("Specify target directory positionally or with --target/--root, not both.")
    raw_target = args.target if args.target is not None else args.target_dir
    target_root = (raw_target or resolve_repo_root()).resolve()
    selected_filter = parse_skills_filter(args.skills)
    try:
        if args.check:
            result = check_skills_sync(target_root, skills=selected_filter)
            if not result.ok:
                for entry in result.drifts:
                    print(f"DRIFT [sync-skills]: {entry}", file=sys.stderr)
                return 1
            print(
                f"PASS [sync-skills]: {len(result.skills)} skill(s) in sync at {result.target_root}"
            )
            return 0
        if args.symlink:
            result = sync_skills_symlink(target_root, skills=selected_filter)
            print(
                f"PASS [sync-skills]: symlinked {result.symlinks_created} skill(s) "
                f"to {result.target_root / SKILLS_DEST_REL}"
            )
            return 0
        result = sync_skills_copy(target_root, skills=selected_filter)
        print(
            f"PASS [sync-skills]: copied {result.files_written} file(s) across "
            f"{len(result.skills)} skill(s) to {result.target_root / SKILLS_DEST_REL}"
        )
        return 0
    except ValueError as exc:
        print(f"FAIL [sync-skills]: {exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"FAIL [sync-skills]: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
