#!/usr/bin/env python3
"""Anti-bloat, anti-padding & security test linter (strict default).

Usage:
    .venv/bin/python scripts/lint_tests.py
    .venv/bin/python scripts/lint_tests.py --strict
    .venv/bin/python scripts/lint_tests.py --generate-baseline
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from eng_guardrails.core.changes import normalize_rel_posix_path
from eng_guardrails.core.env import resolve_repo_root

_REPO_ROOT = resolve_repo_root()

from eng_guardrails.core.guardrails_config import load_guardrails_config  # noqa: E402
from eng_guardrails.stacks.python.lint_tests_lib.anti_padding import (  # noqa: E402
    MIN_TAUTOLOGICAL_MOCKS,
    check_coverage_padding_entries,
    check_e2e_hygiene,
    check_e2e_untracked_skips,
    check_invalid_no_throw_invariant_markers,
    check_no_assertion_tests,
    check_over_mocked_tests,
    check_tautological_mock_tests,
    find_coverage_padding_entries,
    find_e2e_hygiene_violations,
    find_e2e_untracked_skip_files,
    find_no_assertion_tests,
    find_over_mocked_tests,
    find_tautological_mock_tests,
)
from eng_guardrails.stacks.python.lint_tests_lib.checks import (  # noqa: E402
    check_fake_sql_engines,
    check_legacy_story_test_files,
    compute_proportionality_report,
    find_fake_sql_engine_files,
    find_story_test_files,
)
from eng_guardrails.stacks.python.lint_tests_lib.diff_and_routes import (  # noqa: E402
    check_removed_assertions,
    check_unguarded_routes,
    collect_git_test_diff,
    find_unguarded_workspace_or_run_routes,
)
from eng_guardrails.stacks.python.lint_tests_lib.fast_suite_app import (  # noqa: E402
    check_fast_suite_app_violations,
    find_fast_suite_app_violations,
)
from eng_guardrails.stacks.python.lint_tests_lib.quarantine import (  # noqa: E402
    DEFAULT_QUARANTINE_PATH,
    check_test_quarantine,
)

DEFAULT_RATCHET_PATH = Path("scripts/lint_tests_ratchet.json")


def load_ratchet_config(ratchet_path: Path) -> dict[str, list[str]]:
    """Load ratchet allow-lists from JSON config."""
    keys = (
        "fake_sql_engine_files",
        "legacy_story_test_files",
        "redundancy_audit_exempt_files",
        "mutmut_verified_consolidations",
        "unguarded_routes_allowlist",
        "no_assertion_tests_allowlist",
        "over_mocked_tests_allowlist",
        "coverage_padding_allowlist",
        "e2e_wait_for_timeout_allowlist",
        "e2e_untracked_skip_allowlist",
        "fast_suite_create_app_allowlist",
        "tautological_mock_tests_allowlist",
    )
    if not ratchet_path.is_file():
        return {k: [] for k in keys}
    raw = json.loads(ratchet_path.read_text(encoding="utf-8"))
    return {k: list(raw.get(k, [])) for k in keys}


def generate_baseline(repo_root: Path, ratchet_path: Path) -> dict[str, list[str]]:
    """Scan current repo state and write/refresh ratchet allow-lists."""
    existing = load_ratchet_config(ratchet_path)
    lt = load_guardrails_config(repo_root).lint_tests
    wait_hits, _ = find_e2e_hygiene_violations(repo_root)
    payload = {
        "fake_sql_engine_files": find_fake_sql_engine_files(repo_root),
        "legacy_story_test_files": find_story_test_files(repo_root),
        "redundancy_audit_exempt_files": sorted(set(existing["redundancy_audit_exempt_files"])),
        "mutmut_verified_consolidations": sorted(set(existing["mutmut_verified_consolidations"])),
        "unguarded_routes_allowlist": find_unguarded_workspace_or_run_routes(repo_root),
        "no_assertion_tests_allowlist": find_no_assertion_tests(repo_root),
        "over_mocked_tests_allowlist": find_over_mocked_tests(
            repo_root, min_mocks=lt.min_mocks, mock_ratio=lt.mock_ratio
        ),
        "coverage_padding_allowlist": find_coverage_padding_entries(repo_root),
        "e2e_wait_for_timeout_allowlist": wait_hits,
        "e2e_untracked_skip_allowlist": find_e2e_untracked_skip_files(repo_root),
        "fast_suite_create_app_allowlist": find_fast_suite_app_violations(repo_root),
        "tautological_mock_tests_allowlist": find_tautological_mock_tests(
            repo_root, min_mocks=lt.min_tautological_mocks
        ),
    }
    ratchet_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return payload


def _normalize_scoped_files(repo_root: Path, files: Sequence[str]) -> set[str]:
    """Normalize explicit `--files` entries into repo-relative POSIX paths."""
    root_resolved = repo_root.resolve()
    scoped: set[str] = set()
    for raw in files:
        for part in raw.split(","):
            trimmed = part.strip()
            if not trimmed:
                continue
            cand = Path(trimmed)
            if cand.is_absolute():
                try:
                    rel = cand.resolve().relative_to(root_resolved).as_posix()
                except ValueError:
                    rel = normalize_rel_posix_path(trimmed)
            else:
                rel = normalize_rel_posix_path(trimmed)
            if rel:
                scoped.add(rel)
    return scoped


def _filter_scoped(entries: list[str], scoped: set[str] | None, mode: str = "dc") -> list[str]:
    """Filter violation entries to those belonging to `scoped` when scoping is active."""
    if scoped is None:
        return entries
    kept: list[str] = []
    for e in entries:
        if mode == "exact":
            rel = e
        elif mode == "colon":
            rel = e.split(":", 1)[0]
        elif mode == "q":
            if not e.startswith("Unregistered ") or ": " not in e:
                continue
            rel = e.split(": ", 1)[1].split("::", 1)[0]
        else:
            rel = e.split("::", 1)[0]
        if rel in scoped:
            kept.append(e)
    return kept


def run_ratchet(
    repo_root: Path,
    ratchet_path: Path,
    *,
    strict: bool = True,
    diff_text: str | None = None,
    quarantine_path: Path | None = None,
    today: date | None = None,
    files: Sequence[str] | None = None,
) -> tuple[int, list[str]]:
    """Execute all anti-bloat, anti-padding & security checks; return `(rc, lines)`."""
    scoped = _normalize_scoped_files(repo_root, files) if files is not None else None
    if scoped is not None and not scoped:
        return 0, [
            "INFO [lint-tests] scoped: files=0",
            "PASS [lint-tests]: 0 scoped violations (no files in scope)",
        ]
    has_py = scoped is None or any(f.endswith(".py") for f in scoped)
    has_unit_py = scoped is None or any(
        f.startswith("tests/unit/") and f.endswith(".py") for f in scoped
    )
    has_ts = scoped is None or any(f.endswith((".ts", ".tsx")) for f in scoped)
    cfg = load_ratchet_config(ratchet_path)
    failures: list[str] = []
    fake_sql_al = set() if strict else set(cfg["fake_sql_engine_files"])
    consol_al = set(cfg["mutmut_verified_consolidations"])
    redun_al = consol_al if strict else set(cfg["redundancy_audit_exempt_files"]) | consol_al

    def _add(entries: list[str], prefix: str, mode: str = "dc") -> None:
        failures.extend(f"{prefix}{e}" for e in _filter_scoped(entries, scoped, mode))

    if has_unit_py:
        _add(
            check_fake_sql_engines(repo_root, fake_sql_al),
            "[fake-sql] New fake SQL engine in tests/unit: ",
            "exact",
        )
    _add(
        check_legacy_story_test_files(repo_root, set(cfg["legacy_story_test_files"])),
        "[story-filename] New test_story_* file forbidden (use @pytest.mark.story): ",
        "exact",
    )
    eff_diff = collect_git_test_diff(repo_root) if diff_text is None else diff_text
    _add(
        check_removed_assertions(
            eff_diff, redundancy_audit_allowlist=redun_al, repo_root=repo_root
        ),
        "[removed-assert] ",
        "colon",
    )
    if has_py:
        lt = load_guardrails_config(repo_root).lint_tests
        _add(
            check_unguarded_routes(repo_root, set(cfg["unguarded_routes_allowlist"])),
            "[unguarded-route] Missing workspace/run access guard: ",
            "colon",
        )
        _add(
            check_no_assertion_tests(repo_root, set(cfg["no_assertion_tests_allowlist"])),
            "[no-assertion] Python test lacks assertions: ",
        )
        _add(
            check_invalid_no_throw_invariant_markers(repo_root),
            "[no-throw-marker] Invalid @pytest.mark.no_throw_invariant: ",
        )
        _add(
            check_over_mocked_tests(
                repo_root,
                set(cfg["over_mocked_tests_allowlist"]),
                min_mocks=lt.min_mocks,
                mock_ratio=lt.mock_ratio,
            ),
            f"[over-mocked] Python test violates mock ratio "
            f"(>= {lt.min_mocks} mocks, ratio >= {lt.mock_ratio}): ",
        )
        _add(
            check_tautological_mock_tests(
                repo_root,
                set(cfg["tautological_mock_tests_allowlist"]),
                min_mocks=lt.min_tautological_mocks or MIN_TAUTOLOGICAL_MOCKS,
            ),
            f"[tautological-mock] Python test mocks >= {lt.min_tautological_mocks} deps "
            f"with mock-only assertions: ",
        )
        _add(
            check_coverage_padding_entries(repo_root, set(cfg["coverage_padding_allowlist"])),
            "[coverage-padding] Coverage-padding test/file forbidden: ",
        )
        _add(
            check_fast_suite_app_violations(repo_root, set(cfg["fast_suite_create_app_allowlist"])),
            "[fast-suite-app] Use root `seeded_test_app` fixture instead of "
            "create_app()/lazy-app/app.openapi(): ",
        )
    if has_ts:
        new_waits, dot_only = check_e2e_hygiene(
            repo_root, set(cfg["e2e_wait_for_timeout_allowlist"])
        )
        _add(new_waits, "[e2e-sleep] waitForTimeout() forbidden in Playwright E2E: ", "exact")
        _add(dot_only, "[e2e-only] .only() forbidden in Playwright E2E: ", "exact")
        _add(
            check_e2e_untracked_skips(repo_root, set(cfg["e2e_untracked_skip_allowlist"])),
            "[e2e-skip] Untracked .skip()/.fixme() forbidden in Playwright E2E "
            "(add TODO(<key>) or ACTION_ITEM-<id>): ",
            "exact",
        )
    _add(
        check_test_quarantine(repo_root, quarantine_path=quarantine_path, today=today),
        "[quarantine] ",
        "q",
    )

    if scoped is not None:
        lines = [f"INFO [lint-tests] scoped: files={len(scoped)}"]
        if failures:
            lines.extend(f"FAIL [lint-tests] {f}" for f in failures)
            return 1, lines
        lines.append(f"PASS [lint-tests]: 0 scoped violations ({len(scoped)} file(s))")
        return 0, lines

    test_loc, prod_loc, ratio = compute_proportionality_report(repo_root)
    lines = [
        f"INFO [lint-tests] proportionality: test_loc={test_loc} "
        f"prod_loc={prod_loc} ratio={ratio:.2f}"
    ]
    if failures:
        lines.extend(f"FAIL [lint-tests] {f}" for f in failures)
        return 1, lines
    mode_label = "strict" if strict else "ratchet"
    lines.append(
        f"PASS [lint-tests]: 0 {mode_label} violations "
        f"(allowlists: fake_sql={len(fake_sql_al)}, consolidations={len(consol_al)}, "
        f"story_files={len(cfg['legacy_story_test_files'])}, "
        f"no_assert={len(cfg['no_assertion_tests_allowlist'])}, "
        f"over_mocked={len(cfg['over_mocked_tests_allowlist'])}, "
        f"tautological_mock={len(cfg['tautological_mock_tests_allowlist'])}, "
        f"cov_padding={len(cfg['coverage_padding_allowlist'])}, "
        f"e2e_sleep={len(cfg['e2e_wait_for_timeout_allowlist'])}, "
        f"e2e_skip={len(cfg['e2e_untracked_skip_allowlist'])}, "
        f"fast_suite_app={len(cfg['fast_suite_create_app_allowlist'])}, "
        f"unguarded_routes={len(cfg['unguarded_routes_allowlist'])})"
    )
    return 0, lines


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `scripts/lint_tests.py`."""
    parser = argparse.ArgumentParser(description="Anti-bloat & security test linter.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Run strict anti-bloat checks (default mode; 0 fake-SQL & 0 legacy exemptions).",
    )
    parser.add_argument(
        "--ratchet",
        action="store_true",
        help="Run legacy ratchet mode allowing JSON fake_sql/redundancy allowlists.",
    )
    parser.add_argument(
        "--generate-baseline",
        action="store_true",
        help="Generate/refresh scripts/lint_tests_ratchet.json from current repo state",
    )
    parser.add_argument(
        "--ratchet-file",
        type=Path,
        default=DEFAULT_RATCHET_PATH,
        help="Path to ratchet JSON allowlist",
    )
    parser.add_argument(
        "--quarantine-file",
        type=Path,
        default=None,
        help=f"Optional path to quarantine registry JSON (default: {DEFAULT_QUARANTINE_PATH})",
    )
    parser.add_argument(
        "--files", nargs="+", default=None, help="Optional explicit file list to scope lint checks."
    )
    args = parser.parse_args(argv)
    repo_root = resolve_repo_root()
    ratchet_path = (
        args.ratchet_file if args.ratchet_file.is_absolute() else repo_root / args.ratchet_file
    )

    if args.generate_baseline:
        payload = generate_baseline(repo_root, ratchet_path)
        print(
            "GENERATED "
            f"fake_sql={len(payload['fake_sql_engine_files'])} "
            f"story_files={len(payload['legacy_story_test_files'])} "
            f"no_assert={len(payload['no_assertion_tests_allowlist'])} "
            f"over_mocked={len(payload['over_mocked_tests_allowlist'])} "
            f"tautological_mock={len(payload['tautological_mock_tests_allowlist'])} "
            f"cov_padding={len(payload['coverage_padding_allowlist'])} "
            f"e2e_sleep={len(payload['e2e_wait_for_timeout_allowlist'])} "
            f"e2e_skip={len(payload['e2e_untracked_skip_allowlist'])} "
            f"fast_suite_app={len(payload['fast_suite_create_app_allowlist'])} "
            f"unguarded_routes={len(payload['unguarded_routes_allowlist'])}"
        )
        return 0

    strict_mode = bool(args.strict or not args.ratchet)
    ratchet_kwargs: dict[str, Any] = {"strict": strict_mode}
    if args.quarantine_file is not None:
        ratchet_kwargs["quarantine_path"] = (
            args.quarantine_file
            if args.quarantine_file.is_absolute()
            else repo_root / args.quarantine_file
        )
    if args.files is not None:
        ratchet_kwargs["files"] = args.files
    rc, lines = run_ratchet(repo_root, ratchet_path, **ratchet_kwargs)
    for ln in lines:
        print(ln)
    return rc


if __name__ == "__main__":
    sys.exit(main())
