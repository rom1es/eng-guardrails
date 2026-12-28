"""Tool-agnostic `.guardrails.toml` configuration loader with legacy fallback."""

from __future__ import annotations

import fnmatch
import tomllib
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from eng_guardrails.core.changes import normalize_rel_posix_path
from eng_guardrails.core.guardrails_schema import (
    DEFAULT_BARREL_HUB_MODULES as DEFAULT_BARREL_HUB_MODULES,
)
from eng_guardrails.core.guardrails_schema import (
    DEFAULT_DIFF_COVER_MIN as DEFAULT_DIFF_COVER_MIN,
)
from eng_guardrails.core.guardrails_schema import (
    DEFAULT_DIFF_EXCLUDES as DEFAULT_DIFF_EXCLUDES,
)
from eng_guardrails.core.guardrails_schema import (
    DEFAULT_MAX_AGENTS_BYTES as DEFAULT_MAX_AGENTS_BYTES,
)
from eng_guardrails.core.guardrails_schema import (
    DEFAULT_MAX_ALWAYS_ON_BYTES as DEFAULT_MAX_ALWAYS_ON_BYTES,
)
from eng_guardrails.core.guardrails_schema import (
    DEFAULT_MAX_MOCKS_PER_TEST as DEFAULT_MAX_MOCKS_PER_TEST,
)
from eng_guardrails.core.guardrails_schema import (
    DEFAULT_MAX_STORY_FILES as DEFAULT_MAX_STORY_FILES,
)
from eng_guardrails.core.guardrails_schema import (
    DEFAULT_MAX_UNIT_TEST_S as DEFAULT_MAX_UNIT_TEST_S,
)
from eng_guardrails.core.guardrails_schema import (
    DEFAULT_STACK as DEFAULT_STACK,
)
from eng_guardrails.core.guardrails_schema import (
    DEFAULT_TIER1_BRANCH_MIN as DEFAULT_TIER1_BRANCH_MIN,
)
from eng_guardrails.core.guardrails_schema import (
    ArchitectureConfig as ArchitectureConfig,
)
from eng_guardrails.core.guardrails_schema import (
    ClosureConfig as ClosureConfig,
)
from eng_guardrails.core.guardrails_schema import (
    ExtraCheckSpec as ExtraCheckSpec,
)
from eng_guardrails.core.guardrails_schema import (
    FinOpsBaselines as FinOpsBaselines,
)
from eng_guardrails.core.guardrails_schema import (
    GuardrailsConfig as GuardrailsConfig,
)
from eng_guardrails.core.guardrails_schema import (
    IdeConfig as IdeConfig,
)
from eng_guardrails.core.guardrails_schema import (
    LintTestsConfig as LintTestsConfig,
)
from eng_guardrails.core.guardrails_schema import (
    ProjectSkillSpec as ProjectSkillSpec,
)
from eng_guardrails.core.guardrails_schema import (
    ReviewConfig as ReviewConfig,
)
from eng_guardrails.core.guardrails_schema import (
    ReviewLensSpec as ReviewLensSpec,
)
from eng_guardrails.core.guardrails_schema import (
    coerce_architecture_config,
    coerce_closure_config,
    coerce_domain_specs,
    coerce_extra_checks,
    coerce_finops_baselines,
    coerce_float,
    coerce_ide_config,
    coerce_int,
    coerce_lint_tests_config,
    coerce_review_config,
    coerce_str,
    coerce_str_dict,
    coerce_str_frozenset,
    coerce_str_tuple,
    coerce_ts_package_filters,
)

_GLOB_CHARS = ("*", "?", "[")
_DEEP_MERGE_SECTIONS = frozenset(
    {
        "workspace",
        "env",
        "impact",
        "lint_tests",
        "finops",
        "architecture",
        "closure",
        "review",
        "ide",
    }
)


def _normalize_layer_keys(layer: Mapping[str, Any]) -> dict[str, Any]:
    """Canonicalize legacy key aliases per layer so higher layers never mask lower ones."""
    normalized = dict(layer)
    if "unit_test_budget_s" in normalized:
        normalized.pop("max_unit_test_s", None)
    elif "max_unit_test_s" in normalized:
        normalized["unit_test_budget_s"] = normalized.pop("max_unit_test_s")
    return normalized


def _extract_module_table(data: Mapping[str, Any], *, allow_top_level: bool) -> dict[str, Any]:
    modules = data.get("modules")
    if isinstance(modules, Mapping) and isinstance(modules.get("eng-guardrails"), Mapping):
        return _normalize_layer_keys(modules["eng-guardrails"])
    for key in ("eng-guardrails", "guardrails"):
        sub = data.get(key)
        if isinstance(sub, Mapping):
            return _normalize_layer_keys(sub)
    if allow_top_level:
        return _normalize_layer_keys({k: v for k, v in data.items() if k != "modules"})
    return {}


def _merge_dict(base: dict[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if k in _DEEP_MERGE_SECTIONS and isinstance(out.get(k), Mapping) and isinstance(v, Mapping):
            sub = dict(out[k])
            sub.update(v)
            out[k] = sub
        else:
            out[k] = v
    return out


def _merge_adapter_layers(repo_root: Path, config_path: Path | None) -> dict[str, Any]:
    if config_path is not None:
        resolved = config_path if config_path.is_absolute() else (repo_root / config_path)
        if not resolved.is_file():
            raise FileNotFoundError(f"Guardrails config not found: {resolved}")
        data = tomllib.loads(resolved.read_text(encoding="utf-8"))
        return _extract_module_table(data, allow_top_level=True)

    merged: dict[str, Any] = {}
    layers: tuple[tuple[Path, bool], ...] = (
        (repo_root / "_bmad" / "config.toml", False),
        (repo_root / "_bmad" / "custom" / "config.toml", False),
        (repo_root / "_bmad" / "custom" / "eng-guardrails.toml", True),
        (repo_root / ".guardrails.toml", True),
    )
    for path, allow_top in layers:
        if not path.is_file():
            continue
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        layer_tbl = _extract_module_table(data, allow_top_level=allow_top)
        merged = _merge_dict(merged, layer_tbl)
    return merged


def has_configured_guardrails_key(
    repo_root: Path, key: str, *, config_path: Path | None = None
) -> bool:
    """Return True if `key` (or its canonical alias) is explicitly set in guardrails layers."""
    canonical = "unit_test_budget_s" if key == "max_unit_test_s" else key
    merged = _merge_adapter_layers(repo_root.resolve(), config_path)
    return canonical in merged


def load_guardrails_config(repo_root: Path, *, config_path: Path | None = None) -> GuardrailsConfig:
    """Load optional `.guardrails.toml` (with `_bmad/` fallback); zero repo-specific defaults."""
    raw = _merge_adapter_layers(repo_root.resolve(), config_path)
    if not raw:
        return GuardrailsConfig()

    raw_ws = raw.get("workspace")
    ws: Mapping[str, Any] = raw_ws if isinstance(raw_ws, Mapping) else {}
    raw_env = raw.get("env")
    env_tbl: Mapping[str, Any] = raw_env if isinstance(raw_env, Mapping) else {}
    raw_impact = raw.get("impact")
    impact_tbl: Mapping[str, Any] = raw_impact if isinstance(raw_impact, Mapping) else {}

    ts_raw = ws.get("ts_packages", raw.get("ts_packages"))
    test_env_raw = env_tbl.get("test_env") if "test_env" in env_tbl else raw.get("test_env")

    return GuardrailsConfig(
        stack=coerce_str(raw.get("stack"), DEFAULT_STACK),
        diff_cover_min=coerce_int(raw.get("diff_cover_min"), DEFAULT_DIFF_COVER_MIN),
        tier1_branch_min=coerce_float(raw.get("tier1_branch_min"), DEFAULT_TIER1_BRANCH_MIN),
        max_story_files=coerce_int(raw.get("max_story_files"), DEFAULT_MAX_STORY_FILES),
        max_unit_test_s=coerce_float(raw.get("unit_test_budget_s"), DEFAULT_MAX_UNIT_TEST_S),
        max_mocks_per_test=coerce_int(raw.get("max_mocks_per_test"), DEFAULT_MAX_MOCKS_PER_TEST),
        max_agents_bytes=coerce_int(raw.get("max_agents_bytes"), DEFAULT_MAX_AGENTS_BYTES),
        max_always_on_bytes=coerce_int(raw.get("max_always_on_bytes"), DEFAULT_MAX_ALWAYS_ON_BYTES),
        diff_excludes=coerce_str_tuple(raw.get("diff_excludes"), DEFAULT_DIFF_EXCLUDES),
        planning_artifact_excludes=coerce_str_tuple(raw.get("planning_artifact_excludes")),
        implementation_artifacts_prefix=coerce_str(raw.get("implementation_artifacts_prefix")),
        tier1_domain_specs=coerce_domain_specs(raw.get("tier1_domain_specs")),
        tier1_enforced_domains=coerce_str_frozenset(raw.get("tier1_enforced_domains")),
        tier1_wave1_hardened_modules=coerce_str_frozenset(raw.get("tier1_wave1_hardened_modules")),
        barrel_hub_modules=coerce_str_frozenset(raw.get("barrel_hub_modules")),
        lifespan_hub_modules=coerce_str_frozenset(
            impact_tbl.get("lifespan_hub_modules", raw.get("lifespan_hub_modules"))
        ),
        python_pkg_roots=coerce_str_tuple(ws.get("python_pkg_roots", raw.get("python_pkg_roots"))),
        python_src_roots=coerce_str_tuple(ws.get("python_src_roots", raw.get("python_src_roots"))),
        ts_package_filters=coerce_ts_package_filters(ts_raw),
        ts_web_package=coerce_str(ws.get("ts_web_package", raw.get("ts_web_package"))),
        ts_web_root=coerce_str(ws.get("ts_web_root", raw.get("ts_web_root"))),
        ts_ui_roots=coerce_str_tuple(ws.get("ts_ui_roots", raw.get("ts_ui_roots"))),
        site_check_prefixes=coerce_str_tuple(
            ws.get("site_check_prefixes", raw.get("site_check_prefixes"))
        ),
        test_env=coerce_str_dict(test_env_raw),
        env_digest_prefix=coerce_str(env_tbl.get("digest_prefix", raw.get("env_digest_prefix"))),
        e2e_dir=coerce_str(ws.get("e2e_dir", raw.get("e2e_dir"))),
        e2e_env_prefix=coerce_str(ws.get("e2e_env_prefix", raw.get("e2e_env_prefix"))),
        e2e_state_dir=coerce_str(ws.get("e2e_state_dir", raw.get("e2e_state_dir"))),
        always_run_audits=coerce_str_tuple(
            impact_tbl.get("always_run_audits", raw.get("always_run_audits"))
        ),
        hub_wiring_smoke_tests=coerce_str_tuple(
            impact_tbl.get("hub_wiring_smoke_tests", raw.get("hub_wiring_smoke_tests"))
        ),
        lifespan_pg18_smoke_tests=coerce_str_tuple(
            impact_tbl.get("lifespan_pg18_smoke_tests", raw.get("lifespan_pg18_smoke_tests"))
        ),
        connector_protocol_tests=coerce_str_tuple(
            impact_tbl.get("connector_protocol_tests", raw.get("connector_protocol_tests"))
        ),
        extra_static_checks=coerce_extra_checks(raw.get("extra_static_checks")),
        extra_pre_merge_checks=coerce_extra_checks(raw.get("extra_pre_merge_checks")),
        lint_tests=coerce_lint_tests_config(raw.get("lint_tests")),
        finops=coerce_finops_baselines(raw.get("finops")),
        architecture=coerce_architecture_config(raw.get("architecture")),
        closure=coerce_closure_config(raw.get("closure")),
        review=coerce_review_config(raw.get("review")),
        ide=coerce_ide_config(raw.get("ide")),
    )


def expand_check_command(
    command: tuple[str, ...], *, python_bin: str, pnpm_bin: str, node_bin: str
) -> list[str]:
    """Expand `{python}`, `{pnpm}`, and `{node}` placeholders in declarative check commands."""
    mapping = {"{python}": python_bin, "{pnpm}": pnpm_bin, "{node}": node_bin}
    return [mapping.get(tok, tok) for tok in command]


def match_tier1_domain(
    path_str: str, *, domain_specs: Mapping[str, tuple[str, ...]] | None = None
) -> str | None:
    """Return the Tier-1 domain key matching `path_str`, or `None` if standard risk."""
    specs: Mapping[str, tuple[str, ...]] = {} if domain_specs is None else domain_specs
    normalized = normalize_rel_posix_path(path_str)
    for domain, patterns in specs.items():
        if any(pattern in normalized for pattern in patterns):
            return domain
    return None


def is_diff_excluded(path: str, excludes: Iterable[str]) -> bool:
    """Return True when repo-relative `path` matches any `diff_excludes` glob or prefix."""
    norm = normalize_rel_posix_path(path).rstrip("/")
    if not norm or norm == ".":
        return False
    for raw in excludes:
        pat = normalize_rel_posix_path(raw)
        if not pat or pat == ".":
            continue
        if pat.endswith(("/**", "/*", "/")):
            prefix = (
                pat[:-3] if pat.endswith("/**") else pat[:-2] if pat.endswith("/*") else pat
            ).rstrip("/")
            if not prefix:
                continue
            if any(ch in prefix for ch in _GLOB_CHARS):
                if fnmatch.fnmatchcase(norm, f"{prefix}/*"):
                    return True
            elif norm == prefix or norm.startswith(f"{prefix}/"):
                return True
            continue
        if fnmatch.fnmatchcase(norm, pat) or (
            not any(ch in pat for ch in _GLOB_CHARS) and norm.startswith(f"{pat}/")
        ):
            return True
    return False
