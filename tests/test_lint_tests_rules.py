"""Hermetic unit tests for tightened lint_tests rules and prod_loc root discovery."""

from __future__ import annotations

from pathlib import Path

import pytest

from eng_guardrails.stacks.python.lint_tests import run_ratchet
from eng_guardrails.stacks.python.lint_tests_lib.anti_padding import (
    COV_PADDING_FILE_RE,
    find_coverage_padding_entries,
)
from eng_guardrails.stacks.python.lint_tests_lib.checks import (
    compute_proportionality_report,
    find_story_test_files,
    resolve_prod_py_roots,
)


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.mark.parametrize(
    "filename",
    [
        "test_story_15_auth.py",
        "test_story_1_1_legacy.py",
        "TEST_STORY_99.py",
    ],
)
def test_story_filename_flags_legacy_prefix(tmp_path: Path, filename: str) -> None:
    _write(tmp_path / "tests" / filename, "def test_ok():\n    assert 1 == 1\n")
    assert find_story_test_files(tmp_path) == [f"tests/{filename}"]
    rc, lines = run_ratchet(tmp_path, tmp_path / "ratchet.json", strict=True, diff_text="")
    assert rc == 1
    assert any("[story-filename]" in ln and f"tests/{filename}" in ln for ln in lines)


@pytest.mark.parametrize(
    "filename",
    [
        "test_close_story.py",
        "test_generate_story_tlr.py",
        "test_history_view.py",
        "test_epic_summary.py",
    ],
)
def test_story_filename_allows_feature_subject_modules(tmp_path: Path, filename: str) -> None:
    _write(tmp_path / "tests" / filename, "def test_ok():\n    assert 1 == 1\n")
    assert find_story_test_files(tmp_path) == []
    rc, lines = run_ratchet(tmp_path, tmp_path / "ratchet.json", strict=True, diff_text="")
    assert rc == 0, "\n".join(lines)


@pytest.mark.parametrize(
    "filename",
    [
        "test_foo_coverage_padding.py",
        "test_coverage_boost.py",
        "test_auth_extra_coverage.py",
        "test_auth_coverage_suite.py",
        "test_auth_cov.py",
        "test_auth_coverage.py",
        "test_foo_for_90_coverage.py",
    ],
)
def test_cov_padding_regex_and_ratchet_flag_padding_files(tmp_path: Path, filename: str) -> None:
    assert COV_PADDING_FILE_RE.search(filename) is not None
    _write(tmp_path / "tests" / filename, "def test_ok():\n    assert 1 == 1\n")
    assert find_coverage_padding_entries(tmp_path) == [f"tests/{filename}"]
    rc, lines = run_ratchet(tmp_path, tmp_path / "ratchet.json", strict=True, diff_text="")
    assert rc == 1
    assert any("[coverage-padding]" in ln and f"tests/{filename}" in ln for ln in lines)


@pytest.mark.parametrize(
    "filename",
    [
        "test_coverage_gate_base_rev.py",
        "test_stage3_coverage_and_impact_recall.py",
        "test_coverage_audit.py",
        "test_coverage.py",
    ],
)
def test_cov_padding_allows_legitimate_coverage_gate_tests(tmp_path: Path, filename: str) -> None:
    assert COV_PADDING_FILE_RE.search(filename) is None
    _write(tmp_path / "tests" / filename, "def test_ok():\n    assert 1 == 1\n")
    assert find_coverage_padding_entries(tmp_path) == []
    rc, lines = run_ratchet(tmp_path, tmp_path / "ratchet.json", strict=True, diff_text="")
    assert rc == 0, "\n".join(lines)


def test_cov_padding_still_flags_padding_function_in_normal_file(tmp_path: Path) -> None:
    _write(
        tmp_path / "tests" / "test_normal.py",
        "def test_x_for_90_coverage():\n    assert 1 == 1\n",
    )
    assert find_coverage_padding_entries(tmp_path) == [
        "tests/test_normal.py::test_x_for_90_coverage"
    ]
    rc, lines = run_ratchet(tmp_path, tmp_path / "ratchet.json", strict=True, diff_text="")
    assert rc == 1
    assert any("[coverage-padding]" in ln and "test_x_for_90_coverage" in ln for ln in lines)


def test_prod_py_roots_config_precedence(tmp_path: Path) -> None:
    _write(tmp_path / "src" / "pkg" / "a.py", "a = 1\nb = 2\n")
    _write(tmp_path / "custom_src" / "b.py", "x = 1\ny = 2\nz = 3\n")
    _write(tmp_path / "pkg_root" / "c.py", "p = 1\nq = 2\nr = 3\ns = 4\n")
    _write(tmp_path / "tests" / "test_sample.py", "def test_ok():\n    assert 1 == 1\n")

    # 1. Explicit [lint_tests] prod_py_roots wins
    _write(
        tmp_path / ".guardrails.toml",
        '[lint_tests]\nprod_py_roots = ["custom_src"]\n'
        '[workspace]\npython_src_roots = ["src"]\npython_pkg_roots = ["pkg_root"]\n',
    )
    assert resolve_prod_py_roots(tmp_path) == ("custom_src",)
    test_loc, prod_loc, ratio = compute_proportionality_report(tmp_path)
    assert (test_loc, prod_loc, ratio) == (2, 3, 0.67)

    # 2. [workspace] python_src_roots fallback when prod_py_roots unset
    _write(
        tmp_path / ".guardrails.toml",
        '[workspace]\npython_src_roots = ["src"]\npython_pkg_roots = ["pkg_root"]\n',
    )
    assert resolve_prod_py_roots(tmp_path) == ("src",)

    # 3. [workspace] python_pkg_roots fallback when both prod_py_roots and python_src_roots unset
    _write(tmp_path / ".guardrails.toml", '[workspace]\npython_pkg_roots = ["pkg_root"]\n')
    assert resolve_prod_py_roots(tmp_path) == ("pkg_root",)
    _, prod_loc_pkg, _ = compute_proportionality_report(tmp_path)
    assert prod_loc_pkg == 4


def test_prod_py_roots_autodiscovery_layouts(tmp_path: Path) -> None:
    # Standard src-layout
    src_repo = tmp_path / "src_repo"
    _write(src_repo / "src" / "my_pkg" / "mod.py", "a = 1\nb = 2\nc = 3\nd = 4\n")
    _write(src_repo / "tests" / "test_mod.py", "def test_a():\n    assert 1 == 1\n")
    assert resolve_prod_py_roots(src_repo) == ("src",)
    assert compute_proportionality_report(src_repo) == (2, 4, 0.5)

    # pyproject.toml setuptools package-dir = {"" = "lib"}
    lib_repo = tmp_path / "lib_repo"
    _write(
        lib_repo / "pyproject.toml",
        '[tool.setuptools.package-dir]\n"" = "lib"\n',
    )
    _write(lib_repo / "lib" / "mod.py", "x = 1\n")
    assert resolve_prod_py_roots(lib_repo) == ("lib",)

    # Monorepo apps/*/src and packages/*/src
    mono_repo = tmp_path / "mono_repo"
    _write(mono_repo / "apps" / "api" / "src" / "app.py", "x = 1\n")
    _write(mono_repo / "packages" / "core" / "src" / "core.py", "y = 2\n")
    assert resolve_prod_py_roots(mono_repo) == ("apps/api/src", "packages/core/src")

    # Flat-layout single package repo excluding tests/
    flat_repo = tmp_path / "flat_repo"
    _write(flat_repo / "my_pkg" / "__init__.py", "V = 1\n")
    _write(flat_repo / "tests" / "__init__.py", "")
    _write(flat_repo / "scripts" / "__init__.py", "")
    assert resolve_prod_py_roots(flat_repo) == ("my_pkg",)

    # Empty repo safely reports prod_loc=1 without division by zero
    empty_repo = tmp_path / "empty_repo"
    empty_repo.mkdir()
    assert resolve_prod_py_roots(empty_repo) == ()
    assert compute_proportionality_report(empty_repo) == (0, 1, 0.0)
