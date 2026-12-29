"""L1a unit tests for S4 guardrails generalization, BL-19, FinOpsBaselines, and rules split."""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

import pytest

from eng_guardrails.core.env import ToolchainEnv, resolve_venv_dir
from eng_guardrails.core.finops_audit_meta import evaluate_wave3_compliance
from eng_guardrails.core.guardrails_config import GuardrailsConfig, load_guardrails_config
from eng_guardrails.core.guardrails_schema import FinOpsBaselines
from eng_guardrails.core.model_catalog import FALLBACK_MODEL_CATALOG, load_model_catalog_entries
from eng_guardrails.core.token_discovery import default_transcripts_dir
from eng_guardrails.core.transcript_adapter import (
    AntigravityTranscriptAdapter,
    NullTranscriptAdapter,
)
from eng_guardrails.stacks.python.lint_tests_lib.anti_padding import (
    COV_PADDING_FILE_RE,
    find_coverage_padding_entries,
    find_over_mocked_tests,
)
from eng_guardrails.stacks.python.lint_tests_lib.checks import find_story_test_files
from eng_guardrails.stacks.python.static_gates import (
    TS_PACKAGE_FILTERS,
    build_static_gates,
    resolve_mypy_targets,
    resolve_ts_packages,
)
from eng_guardrails.stacks.python.tier1_risk import TIER1_DOMAIN_SPECS, TIER1_WAVE1_HARDENED_MODULES

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_env(repo: Path) -> ToolchainEnv:
    (repo / ".venv" / "bin").mkdir(parents=True, exist_ok=True)
    for b in ("ruff", "mypy", "lint-imports"):
        (repo / ".venv" / "bin" / b).write_text("#!/bin/sh\n", encoding="utf-8")
    return ToolchainEnv(
        repo_root=repo,
        venv_dir=repo / ".venv",
        python_bin=Path(sys.executable),
        ruff_bin=repo / ".venv" / "bin" / "ruff",
        mypy_bin=repo / ".venv" / "bin" / "mypy",
        lint_imports_bin=repo / ".venv" / "bin" / "lint-imports",
        pnpm_bin="pnpm",
        node_bin="node",
        pythonpath=str(repo),
    )


def test_req12_13_synthetic_guardrails_toml_and_clean_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty_cfg = load_guardrails_config(tmp_path)
    assert empty_cfg == GuardrailsConfig()
    assert not TIER1_DOMAIN_SPECS
    assert not TIER1_WAVE1_HARDENED_MODULES
    assert TS_PACKAGE_FILTERS == ()
    assert empty_cfg.test_env == {}
    assert empty_cfg.diff_excludes == ()
    assert empty_cfg.barrel_hub_modules == frozenset()
    assert empty_cfg.ts_package_filters == ()
    assert resolve_mypy_targets(tmp_path, ["pyproject.toml"]) == []
    assert resolve_ts_packages(tmp_path, ["apps/web/a.ts"], force_all=True) == []

    monkeypatch.delenv("ENG_GUARDRAILS_VENV", raising=False)
    with pytest.raises(RuntimeError, match="ENG_GUARDRAILS_VENV"):
        resolve_venv_dir(tmp_path)
    custom_venv = tmp_path / "alt_venv"
    (custom_venv / "bin").mkdir(parents=True)
    (custom_venv / "bin" / "python").write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setenv("ENG_GUARDRAILS_VENV", str(custom_venv))
    assert resolve_venv_dir(tmp_path) == custom_venv

    repo = tmp_path / "acme_repo"
    (repo / "services" / "billing").mkdir(parents=True)
    (repo / "services" / "billing" / "charge.py").write_text("X = 1\n", encoding="utf-8")
    (repo / "web").mkdir(parents=True)
    (repo / "web" / "package.json").write_text("{}", encoding="utf-8")
    (repo / "scripts").mkdir(parents=True)
    (repo / "scripts" / "custom_lint.py").write_text("print('ok')\n", encoding="utf-8")
    (repo / ".guardrails.toml").write_text(
        'stack = "python-vite"\n'
        "diff_cover_min = 88\n"
        'diff_excludes = ["dist/**"]\n'
        'barrel_hub_modules = ["acme.hub"]\n'
        "[workspace]\n"
        'python_pkg_roots = ["services/billing"]\n'
        'ts_web_package = "@acme/web"\n'
        'ts_web_root = "web"\n'
        "[workspace.ts_packages]\n"
        'web = "@acme/web"\n'
        "[env.test_env]\n"
        'ACME_ENV = "ci"\n'
        "[tier1_domain_specs]\n"
        'billing = ["services/billing/"]\n'
        "[lint_tests]\n"
        "min_mocks = 4\n"
        "mock_ratio = 1.5\n"
        'story_test_roots = ["tests", "web"]\n'
        "[finops]\n"
        "wtu_per_story_target = 2000000.0\n"
        "deep_share_cap_pct = 5.0\n"
        "[[extra_static_checks]]\n"
        'name = "acme-lint"\n'
        'command = ["{python}", "scripts/custom_lint.py"]\n'
        'required_path = "scripts/custom_lint.py"\n',
        encoding="utf-8",
    )
    cfg = load_guardrails_config(repo)
    assert cfg.stack == "python-vite"
    assert cfg.diff_cover_min == 88
    assert cfg.python_pkg_roots == ("services/billing",)
    assert cfg.ts_package_filters == (("web", "@acme/web"),)
    assert cfg.test_env == {"ACME_ENV": "ci"}
    assert cfg.tier1_domain_specs == {"billing": ("services/billing/",)}
    assert cfg.lint_tests.min_mocks == 4
    assert cfg.lint_tests.mock_ratio == 1.5
    assert cfg.finops.wtu_per_story_target == 2_000_000.0
    assert cfg.finops.deep_share_cap_pct == 5.0

    env_info = _make_env(repo)
    gates, _ = build_static_gates(
        env_info, touched_files=["services/billing/charge.py"], no_skip=True
    )
    gate_map = dict(gates)
    assert "acme-lint" in gate_map
    assert "ts-lint:@acme/web" in gate_map
    assert "services/billing" in gate_map["mypy"]
    monkeypatch.delenv("SAMPLE_ENV", raising=False)
    assert "SAMPLE_ENV" not in env_info.subprocess_env()


def test_req14_bl19_mock_ratio_cov_padding_and_story_epic_roots(tmp_path: Path) -> None:
    assert COV_PADDING_FILE_RE.search("test_auth_coverage_suite.py") is not None
    assert COV_PADDING_FILE_RE.search("test_auth_cov.py") is not None
    assert COV_PADDING_FILE_RE.search("test_auth_coverage.py") is not None
    assert COV_PADDING_FILE_RE.search("test_coverage_gate_base_rev.py") is None
    assert COV_PADDING_FILE_RE.search("test_stage3_coverage_and_impact_recall.py") is None

    repo = tmp_path / "bl19"
    (repo / "tests" / "unit").mkdir(parents=True)
    (repo / "apps" / "web" / "src").mkdir(parents=True)
    (repo / "packages" / "ui").mkdir(parents=True)
    (repo / ".guardrails.toml").write_text(
        "[lint_tests]\n"
        "min_mocks = 3\n"
        "mock_ratio = 2.0\n"
        'story_test_roots = ["tests", "apps/web", "packages"]\n',
        encoding="utf-8",
    )
    (repo / "tests" / "unit" / "test_over_mock.py").write_text(
        "from unittest.mock import Mock\n"
        "def test_ratio_bad():\n"
        "    a, b, c, d = Mock(), Mock(), Mock(), Mock()\n"
        "    assert a is not None and b != c and d\n"
        "def test_ratio_ok():\n"
        "    a, b, c = Mock(), Mock(), Mock()\n"
        "    assert a == 1\n"
        "    assert b == 2\n",
        encoding="utf-8",
    )
    (repo / "tests" / "unit" / "test_foo_coverage_suite.py").write_text(
        "def test_ok():\n    assert 1 == 1\n", encoding="utf-8"
    )
    (repo / "tests" / "unit" / "test_history_view.py").write_text(
        "def test_ok():\n    assert 1 == 1\n", encoding="utf-8"
    )
    (repo / "tests" / "unit" / "test_close_story.py").write_text(
        "def test_ok():\n    assert 1 == 1\n", encoding="utf-8"
    )
    (repo / "apps" / "web" / "src" / "epicSetup.ts").write_text("export {};\n", encoding="utf-8")
    (repo / "packages" / "ui" / "StoryHelper.tsx").write_text("export {};\n", encoding="utf-8")
    (repo / "apps" / "web" / "src" / "test_story_1_setup.ts").write_text(
        "export {};\n", encoding="utf-8"
    )
    (repo / "packages" / "ui" / "test_story_2_helper.tsx").write_text(
        "export {};\n", encoding="utf-8"
    )

    assert find_over_mocked_tests(repo) == ["tests/unit/test_over_mock.py::test_ratio_bad"]
    assert "tests/unit/test_foo_coverage_suite.py" in find_coverage_padding_entries(repo)
    story_hits = find_story_test_files(repo)
    assert story_hits == [
        "apps/web/src/test_story_1_setup.ts",
        "packages/ui/test_story_2_helper.tsx",
    ]


def test_req15_finops_baselines_model_catalog_and_transcript_adapter(tmp_path: Path) -> None:
    baselines = FinOpsBaselines(wtu_per_story_target=1_000_000.0, deep_share_cap_pct=4.0)
    rows = evaluate_wave3_compliance(
        {
            "weighted_cost_units": 1_500_000.0,
            "weighted_cost_by_tier": {"deep": 75_000.0},
            "root_peak_context_tokens": 100_000,
            "duplicate_read_rate": 0.01,
        },
        [],
        stories_count=1,
        baselines=baselines,
    )
    by_ctrl = {r["control"]: r for r in rows}
    assert by_ctrl["WtU / story"]["verdict"] == "FAIL"
    assert "<= 1.00M WtU" in by_ctrl["WtU / story"]["target"]
    assert by_ctrl["deep (3.0x) share"]["verdict"] == "FAIL"

    missing_catalog = tmp_path / "absent" / "model-catalog.toml"
    fallback_entries = load_model_catalog_entries(catalog_path=missing_catalog)
    assert len(fallback_entries) == len(FALLBACK_MODEL_CATALOG)

    custom_catalog = tmp_path / "custom-catalog.toml"
    custom_catalog.write_text('[[models]]\nid = "acme-tiny"\ntier = "quick"\n', encoding="utf-8")
    custom_entries = load_model_catalog_entries(catalog_path=custom_catalog)
    assert [(e.id, e.tier) for e in custom_entries] == [("acme-tiny", "quick")]

    assert default_transcripts_dir(adapter=NullTranscriptAdapter()) is None
    absent_home = tmp_path / "no_gemini_home"
    ag = AntigravityTranscriptAdapter(home=absent_home)
    assert ag.transcripts_dir() is None
    assert ag.summaries_db_path() is None


def test_req16_split_rules_toml_separation() -> None:
    generic_path = (
        Path(__file__).resolve().parents[1] / "bmad-module" / "assets" / "rules-generic.toml"
    )
    generic_txt = generic_path.read_text(encoding="utf-8")

    generic_data = tomllib.loads(generic_txt)
    assert generic_data.get("rules")
    for forbidden in ("arch-" + "or" + "cia", "ARCHITECTURE-SPINE", "R-CORE-", "OR" + "CIA"):
        assert forbidden not in generic_txt, f"Leak {forbidden!r} in rules-generic.toml"
