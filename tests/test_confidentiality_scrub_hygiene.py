"""Hygiene guard enforcing zero configured confidential terms in tracked files."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TERMS_ENV_VAR = "CONFIDENTIALITY_SCRUB_TERMS"


def load_scrub_terms() -> tuple[str, ...]:
    """Load comma-separated confidential terms from env var (empty when unconfigured)."""
    raw = os.environ.get(TERMS_ENV_VAR, "")
    return tuple(tok.strip() for tok in raw.split(",") if tok.strip())


def _compile_pattern(terms: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile("|".join(re.escape(tok) for tok in terms), re.IGNORECASE)


def _tracked_files(repo_root: Path = REPO_ROOT, *, existing_only: bool = False) -> list[str]:
    out = subprocess.check_output(["git", "ls-files", "-z"], cwd=repo_root)
    paths = [p.decode("utf-8", errors="surrogateescape") for p in out.split(b"\x00") if p]
    if existing_only:
        return [rel for rel in paths if (repo_root / rel).is_file()]
    return paths


def find_scrub_filename_violations(
    repo_root: Path = REPO_ROOT,
    terms: tuple[str, ...] | None = None,
) -> list[str]:
    """Return tracked existing filenames matching any configured confidential term."""
    active = load_scrub_terms() if terms is None else terms
    if not active:
        return []
    pattern = _compile_pattern(active)
    return [rel for rel in _tracked_files(repo_root, existing_only=True) if pattern.search(rel)]


def find_scrub_content_violations(
    repo_root: Path = REPO_ROOT,
    terms: tuple[str, ...] | None = None,
) -> list[str]:
    """Return `<rel>:<lineno>` hits in existing tracked text files."""
    active = load_scrub_terms() if terms is None else terms
    if not active:
        return []
    pattern = "|".join(re.escape(tok) for tok in active)
    proc = subprocess.run(
        ["git", "grep", "-n", "-I", "-i", "-E", "--no-color", pattern],
        cwd=repo_root,
        capture_output=True,
        text=True,
        errors="ignore",
        check=False,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(f"git grep failed ({proc.returncode}): {proc.stderr.strip()}")
    violations: list[str] = []
    for line in proc.stdout.splitlines():
        if not line:
            continue
        parts = line.split(":", 2)
        if len(parts) >= 2 and (repo_root / parts[0]).is_file():
            violations.append(f"{parts[0]}:{parts[1]}")
    return violations


def test_tracked_filenames_contain_zero_scrub_terms() -> None:
    """Every tracked filename in git must be free of configured confidential terms."""
    terms = load_scrub_terms()
    if not terms:
        pytest.skip(f"{TERMS_ENV_VAR} not configured in this environment")
    violations = find_scrub_filename_violations(REPO_ROOT, terms=terms)
    assert violations == [], f"Confidential term in tracked filenames: {violations[:20]}"


def test_tracked_text_files_contain_zero_scrub_terms() -> None:
    """Every tracked text file must contain zero matches for configured confidential terms."""
    terms = load_scrub_terms()
    if not terms:
        pytest.skip(f"{TERMS_ENV_VAR} not configured in this environment")
    violations = find_scrub_content_violations(REPO_ROOT, terms=terms)
    assert violations == [], f"Confidential term hits ({len(violations)}): {violations[:20]}"


def _init_git_repo_with_files(repo_root: Path, files: dict[str, str]) -> None:
    subprocess.run(["git", "init"], cwd=repo_root, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.invalid"],
        cwd=repo_root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Guardrails Test"],
        cwd=repo_root,
        check=True,
        capture_output=True,
    )
    for rel, content in files.items():
        target = repo_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_root, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "initial"],
        cwd=repo_root,
        check=True,
        capture_output=True,
    )


def test_confidentiality_scrub_skips_unstaged_deleted_tracked_files(tmp_path: Path) -> None:
    """Unstaged deleted tracked files must not raise FileNotFoundError."""
    sample_terms = ("secret_tok_alpha", "secret_tok_beta")
    _init_git_repo_with_files(
        tmp_path,
        {
            "src/keep.ts": "export const ok = true;\n",
            "src/removed.tsx": "export const removed = 1;\n",
        },
    )
    (tmp_path / "src/removed.tsx").unlink()

    assert find_scrub_filename_violations(tmp_path, terms=sample_terms) == []
    assert find_scrub_content_violations(tmp_path, terms=sample_terms) == []


def test_confidentiality_scrub_still_detects_violation_in_remaining_tracked_file(
    tmp_path: Path,
) -> None:
    """Unstaged deletions must not mask confidentiality violations in remaining tracked files."""
    sample_terms = ("secret_tok_alpha",)
    _init_git_repo_with_files(
        tmp_path,
        {
            "deleted.txt": "clean file\n",
            "remaining.txt": "leak=secret_tok_alpha\n",
        },
    )
    (tmp_path / "deleted.txt").unlink()

    assert find_scrub_content_violations(tmp_path, terms=sample_terms) == ["remaining.txt:1"]
