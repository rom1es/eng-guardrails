"""Tool-agnostic guardrails dataclasses and TOML coercion helpers (zero project defaults)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from eng_guardrails.core.guardrails_workflow_schema import (
    ArchitectureConfig as ArchitectureConfig,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    ClosureConfig as ClosureConfig,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    ExtraCheckSpec as ExtraCheckSpec,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    IdeConfig as IdeConfig,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    ProjectSkillSpec as ProjectSkillSpec,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    ReviewConfig as ReviewConfig,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    ReviewLensSpec as ReviewLensSpec,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    coerce_architecture_config as coerce_architecture_config,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    coerce_bool as coerce_bool,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    coerce_closure_config as coerce_closure_config,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    coerce_extra_checks as coerce_extra_checks,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    coerce_ide_config as coerce_ide_config,
)
from eng_guardrails.core.guardrails_workflow_schema import (
    coerce_review_config as coerce_review_config,
)

DEFAULT_STACK = "generic"
DEFAULT_DIFF_COVER_MIN = 80
DEFAULT_TIER1_BRANCH_MIN = 80.0
DEFAULT_MAX_STORY_FILES = 15
DEFAULT_MAX_UNIT_TEST_S = 1.0
DEFAULT_MAX_MOCKS_PER_TEST = 10
DEFAULT_MAX_AGENTS_BYTES = 4096
DEFAULT_MAX_ALWAYS_ON_BYTES = 20480
DEFAULT_DIFF_EXCLUDES: tuple[str, ...] = ()
DEFAULT_BARREL_HUB_MODULES: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class LintTestsConfig:
    """Configurable test-linter thresholds and repository layout selectors (`BL-19`)."""

    min_mocks: int = 3
    mock_ratio: float = 2.0
    min_tautological_mocks: int = 3
    story_test_roots: tuple[str, ...] = ("tests",)
    fast_suite_roots: tuple[str, ...] = ("tests/unit", "tests/security", "tests/evals")
    exempt_factory_files: frozenset[str] = frozenset()
    forbidden_app_factories: frozenset[str] = frozenset({"create_app"})
    lazy_app_modules: frozenset[str] = frozenset()
    api_app_dir: str = ""
    api_src_root: str = ""
    api_module_prefix: str = ""
    route_guard_tokens: tuple[str, ...] = ()
    e2e_dir: str = ""
    ts_test_roots: tuple[str, ...] = ()
    prod_py_roots: tuple[str, ...] = ()
    prod_ts_roots: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FinOpsBaselines:
    """Configurable FinOps compliance thresholds."""

    wtu_per_story_target: float = 3_790_000.0
    deep_share_baseline_pct: float = 6.1
    deep_share_cap_pct: float = 7.0
    root_peak_target: int = 180_000
    root_peak_hard_cap: int = 220_000
    plan_peak_target: int = 60_000
    plan_turns_target: int = 12
    coordinator_turns_cap: int = 45
    exec_turns_hard_cap: int = 65
    q08b_git_wtu_cap: float = 350_000.0
    dup_read_rate_cap: float = 0.05
    verbose_output_threshold: int = 1_500
    model_catalog_path: str = ""


@dataclass(frozen=True, slots=True)
class GuardrailsConfig:
    """Overridable deterministic guardrails thresholds and project adapter selectors."""

    stack: str = DEFAULT_STACK
    diff_cover_min: int = DEFAULT_DIFF_COVER_MIN
    tier1_branch_min: float = DEFAULT_TIER1_BRANCH_MIN
    max_story_files: int = DEFAULT_MAX_STORY_FILES
    max_unit_test_s: float = DEFAULT_MAX_UNIT_TEST_S
    max_mocks_per_test: int = DEFAULT_MAX_MOCKS_PER_TEST
    max_agents_bytes: int = DEFAULT_MAX_AGENTS_BYTES
    max_always_on_bytes: int = DEFAULT_MAX_ALWAYS_ON_BYTES
    diff_excludes: tuple[str, ...] = DEFAULT_DIFF_EXCLUDES
    planning_artifact_excludes: tuple[str, ...] = ()
    implementation_artifacts_prefix: str = ""
    tier1_domain_specs: dict[str, tuple[str, ...]] = field(default_factory=dict)
    tier1_enforced_domains: frozenset[str] = frozenset()
    tier1_wave1_hardened_modules: frozenset[str] = frozenset()
    barrel_hub_modules: frozenset[str] = DEFAULT_BARREL_HUB_MODULES
    lifespan_hub_modules: frozenset[str] = frozenset()
    python_pkg_roots: tuple[str, ...] = ()
    python_src_roots: tuple[str, ...] = ()
    ts_package_filters: tuple[tuple[str, str], ...] = ()
    ts_web_package: str = ""
    ts_web_root: str = ""
    ts_ui_roots: tuple[str, ...] = ()
    site_check_prefixes: tuple[str, ...] = ()
    test_env: dict[str, str] = field(default_factory=dict)
    env_digest_prefix: str = ""
    e2e_dir: str = ""
    e2e_env_prefix: str = ""
    e2e_state_dir: str = ""
    always_run_audits: tuple[str, ...] = ()
    hub_wiring_smoke_tests: tuple[str, ...] = ()
    lifespan_pg18_smoke_tests: tuple[str, ...] = ()
    connector_protocol_tests: tuple[str, ...] = ()
    extra_static_checks: tuple[ExtraCheckSpec, ...] = ()
    extra_pre_merge_checks: tuple[ExtraCheckSpec, ...] = ()
    lint_tests: LintTestsConfig = field(default_factory=LintTestsConfig)
    finops: FinOpsBaselines = field(default_factory=FinOpsBaselines)
    architecture: ArchitectureConfig = field(default_factory=ArchitectureConfig)
    closure: ClosureConfig = field(default_factory=ClosureConfig)
    review: ReviewConfig = field(default_factory=ReviewConfig)
    ide: IdeConfig = field(default_factory=IdeConfig)

    @property
    def unit_test_budget_s(self) -> float:
        """Canonical alias for `max_unit_test_s` matching `bmod.toml` config questions."""
        return self.max_unit_test_s


def coerce_int(raw: Any, default: int) -> int:
    """Coerce an int-like TOML value with boolean rejection."""
    if isinstance(raw, bool):
        return default
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw)
    if isinstance(raw, str) and raw.strip():
        return int(float(raw.strip()))
    return default


def coerce_float(raw: Any, default: float) -> float:
    """Coerce a float-like TOML value with boolean rejection."""
    if isinstance(raw, bool):
        return default
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, str) and raw.strip():
        return float(raw.strip())
    return default


def coerce_str(raw: Any, default: str = "") -> str:
    """Coerce a non-empty stripped string value."""
    return raw.strip() if isinstance(raw, str) and raw.strip() else default


def coerce_str_tuple(raw: Any, default: tuple[str, ...] = ()) -> tuple[str, ...]:
    """Coerce a list/tuple TOML value into a stripped tuple of non-empty strings."""
    if isinstance(raw, (list, tuple)):
        return tuple(str(x).strip() for x in raw if str(x).strip())
    return default


def coerce_str_frozenset(raw: Any, default: frozenset[str] = frozenset()) -> frozenset[str]:
    """Coerce a list/tuple TOML value into a frozenset of non-empty strings."""
    if isinstance(raw, (list, tuple)):
        return frozenset(str(x).strip() for x in raw if str(x).strip())
    return default


def coerce_str_dict(raw: Any) -> dict[str, str]:
    """Coerce a TOML mapping into a flat `dict[str, str]`."""
    if not isinstance(raw, Mapping):
        return {}
    return {str(k).strip(): str(v) for k, v in raw.items() if isinstance(k, str) and str(k).strip()}


def coerce_domain_specs(raw: Any) -> dict[str, tuple[str, ...]]:
    """Coerce `[tier1_domain_specs]` into `{domain: (pattern, ...)}`."""
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, tuple[str, ...]] = {}
    for domain, patterns in raw.items():
        if isinstance(domain, str) and isinstance(patterns, (list, tuple)):
            out[domain] = tuple(str(p).strip() for p in patterns if str(p).strip())
    return out


def coerce_ts_package_filters(raw: Any) -> tuple[tuple[str, str], ...]:
    """Coerce `[workspace.ts_packages]` mapping or list of `[prefix, pkg_name]` pairs."""
    if isinstance(raw, Mapping):
        return tuple(
            (str(k).strip(), str(v).strip())
            for k, v in raw.items()
            if str(k).strip() and str(v).strip()
        )
    if isinstance(raw, (list, tuple)):
        pairs: list[tuple[str, str]] = []
        for item in raw:
            if isinstance(item, Mapping):
                p, n = coerce_str(item.get("path")), coerce_str(item.get("name"))
                if p and n:
                    pairs.append((p, n))
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                p, n = coerce_str(item[0]), coerce_str(item[1])
                if p and n:
                    pairs.append((p, n))
        return tuple(pairs)
    return ()


def coerce_lint_tests_config(raw: Any) -> LintTestsConfig:
    """Coerce `[lint_tests]` TOML table into `LintTestsConfig`."""
    defaults = LintTestsConfig()
    if not isinstance(raw, Mapping):
        return defaults
    return LintTestsConfig(
        min_mocks=max(1, coerce_int(raw.get("min_mocks"), defaults.min_mocks)),
        mock_ratio=max(0.1, coerce_float(raw.get("mock_ratio"), defaults.mock_ratio)),
        min_tautological_mocks=max(
            1, coerce_int(raw.get("min_tautological_mocks"), defaults.min_tautological_mocks)
        ),
        story_test_roots=coerce_str_tuple(raw.get("story_test_roots"), defaults.story_test_roots),
        fast_suite_roots=coerce_str_tuple(raw.get("fast_suite_roots"), defaults.fast_suite_roots),
        exempt_factory_files=coerce_str_frozenset(raw.get("exempt_factory_files")),
        forbidden_app_factories=coerce_str_frozenset(
            raw.get("forbidden_app_factories"), defaults.forbidden_app_factories
        ),
        lazy_app_modules=coerce_str_frozenset(raw.get("lazy_app_modules")),
        api_app_dir=coerce_str(raw.get("api_app_dir")),
        api_src_root=coerce_str(raw.get("api_src_root")),
        api_module_prefix=coerce_str(raw.get("api_module_prefix")),
        route_guard_tokens=coerce_str_tuple(raw.get("route_guard_tokens")),
        e2e_dir=coerce_str(raw.get("e2e_dir")),
        ts_test_roots=coerce_str_tuple(raw.get("ts_test_roots")),
        prod_py_roots=coerce_str_tuple(raw.get("prod_py_roots")),
        prod_ts_roots=coerce_str_tuple(raw.get("prod_ts_roots")),
    )


def coerce_finops_baselines(raw: Any) -> FinOpsBaselines:
    """Coerce `[finops]` TOML table into `FinOpsBaselines`."""
    d = FinOpsBaselines()
    if not isinstance(raw, Mapping):
        return d
    return FinOpsBaselines(
        wtu_per_story_target=coerce_float(raw.get("wtu_per_story_target"), d.wtu_per_story_target),
        deep_share_baseline_pct=coerce_float(
            raw.get("deep_share_baseline_pct"), d.deep_share_baseline_pct
        ),
        deep_share_cap_pct=coerce_float(raw.get("deep_share_cap_pct"), d.deep_share_cap_pct),
        root_peak_target=coerce_int(raw.get("root_peak_target"), d.root_peak_target),
        root_peak_hard_cap=coerce_int(raw.get("root_peak_hard_cap"), d.root_peak_hard_cap),
        plan_peak_target=coerce_int(raw.get("plan_peak_target"), d.plan_peak_target),
        plan_turns_target=coerce_int(raw.get("plan_turns_target"), d.plan_turns_target),
        coordinator_turns_cap=coerce_int(raw.get("coordinator_turns_cap"), d.coordinator_turns_cap),
        exec_turns_hard_cap=coerce_int(raw.get("exec_turns_hard_cap"), d.exec_turns_hard_cap),
        q08b_git_wtu_cap=coerce_float(raw.get("q08b_git_wtu_cap"), d.q08b_git_wtu_cap),
        dup_read_rate_cap=coerce_float(raw.get("dup_read_rate_cap"), d.dup_read_rate_cap),
        verbose_output_threshold=coerce_int(
            raw.get("verbose_output_threshold"), d.verbose_output_threshold
        ),
        model_catalog_path=coerce_str(raw.get("model_catalog_path")),
    )
