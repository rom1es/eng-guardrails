"""Playwright E2E hygiene checks split from `anti_padding.py` (`BL-19`, `<= 400` L)."""

from __future__ import annotations

import re
from pathlib import Path

from eng_guardrails.core.guardrails_config import load_guardrails_config

E2E_WAIT_TIMEOUT_RE = re.compile(r"\bwaitForTimeout\s*\(")
E2E_DOT_ONLY_RE = re.compile(r"\b(?:test|describe)\.only\s*\(")
E2E_SKIP_OR_FIXME_RE = re.compile(r"\b(?:test|describe)\.(?:skip|fixme)\s*\(")
E2E_COMMENT_LINE_RE = re.compile(r"^\s*(?://|\*)")
E2E_TRACKING_REF_RE = re.compile(r"(?:\bTODO\([^)\s][^)]*\)|\bACTION_ITEM-[A-Za-z0-9._-]+\b)")


def _resolve_e2e_dir(repo_root: Path, e2e_dir: str | None) -> Path | None:
    rel = e2e_dir if e2e_dir is not None else load_guardrails_config(repo_root).lint_tests.e2e_dir
    if not rel:
        rel = load_guardrails_config(repo_root).e2e_dir
    if not rel:
        return None
    target = repo_root / rel
    return target if target.is_dir() else None


def find_e2e_hygiene_violations(
    repo_root: Path, *, e2e_dir: str | None = None
) -> tuple[list[str], list[str]]:
    """Return `(wait_for_timeout_files, dot_only_files)` under configured E2E directory."""
    resolved = _resolve_e2e_dir(repo_root, e2e_dir)
    if resolved is None:
        return [], []
    wait_hits: list[str] = []
    only_hits: list[str] = []
    for path in sorted(resolved.rglob("*.ts")):
        rel = path.relative_to(repo_root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        if E2E_WAIT_TIMEOUT_RE.search(text):
            wait_hits.append(rel)
        if E2E_DOT_ONLY_RE.search(text):
            only_hits.append(rel)
    return wait_hits, only_hits


def check_e2e_hygiene(
    repo_root: Path, wait_allowlist: set[str], *, e2e_dir: str | None = None
) -> tuple[list[str], list[str]]:
    """Return `(new_wait_for_timeout_files, dot_only_files)` (`dot_only` has 0 allowlist)."""
    wait_hits, only_hits = find_e2e_hygiene_violations(repo_root, e2e_dir=e2e_dir)
    return [rel for rel in wait_hits if rel not in wait_allowlist], only_hits


def _has_untracked_e2e_skip(text: str) -> bool:
    prev_non_empty = ""
    for line in text.splitlines():
        if not line.strip():
            continue
        if E2E_COMMENT_LINE_RE.match(line):
            prev_non_empty = line
            continue
        if E2E_SKIP_OR_FIXME_RE.search(line):
            has_tracking = bool(
                E2E_TRACKING_REF_RE.search(line) or E2E_TRACKING_REF_RE.search(prev_non_empty)
            )
            if not has_tracking:
                return True
        prev_non_empty = line
    return False


def find_e2e_untracked_skip_files(repo_root: Path, *, e2e_dir: str | None = None) -> list[str]:
    """Return sorted E2E `.ts` paths containing untracked `.skip`/`.fixme` calls."""
    resolved = _resolve_e2e_dir(repo_root, e2e_dir)
    if resolved is None:
        return []
    flagged: list[str] = []
    for path in sorted(resolved.rglob("*.ts")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if _has_untracked_e2e_skip(text):
            flagged.append(path.relative_to(repo_root).as_posix())
    return sorted(flagged)


def check_e2e_untracked_skips(
    repo_root: Path, skip_allowlist: set[str], *, e2e_dir: str | None = None
) -> list[str]:
    """Fail on any non-allowlisted E2E `.ts` file with untracked `.skip`/`.fixme`."""
    return [
        rel
        for rel in find_e2e_untracked_skip_files(repo_root, e2e_dir=e2e_dir)
        if rel not in skip_allowlist
    ]
