"""Tier-1 risk domain evaluation and Cobertura branch coverage (config-driven)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from eng_guardrails.core.changes import normalize_rel_posix_path

TIER1_TARGET_BRANCH_PERCENT = 80.0
TIER1_ABSOLUTE_MODULE_FLOOR_PERCENT = 70.0
# Tool-agnostic empty defaults; project domains live in `.guardrails.toml`.
TIER1_DEFAULT_ENFORCED_DOMAINS: frozenset[str] = frozenset()
TIER1_ENFORCED_DOMAINS: frozenset[str] = TIER1_DEFAULT_ENFORCED_DOMAINS
TIER1_WAVE1_HARDENED_MODULES: frozenset[str] = frozenset()
TIER1_MODULE_RATCHET_FLOORS: dict[str, tuple[float, str]] = {}
TIER1_DOMAIN_SPECS: dict[str, tuple[str, ...]] = {}


@dataclass(frozen=True)
class Tier1ModuleCoverage:
    """Measured branch and line coverage for a single Tier-1 module."""

    filename: str
    branch_percent: float
    line_percent: float


def match_tier1_domain(
    path_str: str, *, domain_specs: dict[str, tuple[str, ...]] | None = None
) -> str | None:
    """Return the Tier-1 domain key matching `path_str`, or `None` if standard risk."""
    specs = TIER1_DOMAIN_SPECS if domain_specs is None else domain_specs
    normalized = normalize_rel_posix_path(path_str)
    for domain, patterns in specs.items():
        if any(pattern in normalized for pattern in patterns):
            return domain
    return None


def _parse_rate_percent(raw_rate: str | None) -> float | None:
    if raw_rate is None:
        return None
    try:
        return float(raw_rate) * 100.0
    except ValueError:
        return None


def _resolve_module_floor(
    filename: str,
    *,
    target_percent: float,
    ratchet_floors: dict[str, tuple[float, str]],
    absolute_module_floor: float = TIER1_ABSOLUTE_MODULE_FLOOR_PERCENT,
) -> tuple[float, str | None, bool]:
    """Return `(required_branch_floor, ratchet_note, clamped_by_abs_floor)` for `filename`."""
    normalized = filename.replace("\\", "/")
    effective_abs_floor = min(absolute_module_floor, target_percent)
    for suffix, (floor_pct, note) in ratchet_floors.items():
        if normalized.endswith(suffix):
            bounded = min(floor_pct, target_percent)
            if bounded < effective_abs_floor:
                return effective_abs_floor, note, True
            return bounded, note, False
    return target_percent, None, False


def _is_touched_module(module_filename: str, touched_norm: frozenset[str]) -> bool:
    return any(t == module_filename or t.endswith(f"/{module_filename}") for t in touched_norm)


def evaluate_tier1_coverage_xml(
    xml_path: Path,
    *,
    enforce_domains: frozenset[str] = frozenset(),
    target_percent: float = TIER1_TARGET_BRANCH_PERCENT,
    absolute_module_floor: float = TIER1_ABSOLUTE_MODULE_FLOOR_PERCENT,
    ratchet_floors: dict[str, tuple[float, str]] | None = None,
    domain_specs: dict[str, tuple[str, ...]] | None = None,
    fail_on_missing: bool = False,
    touched_files: Sequence[str] | None = None,
) -> tuple[int, str]:
    """Report Tier-1 per-module branch coverage; fail on `enforce_domains` floor violations."""
    if not xml_path.is_file():
        if fail_on_missing:
            return 1, f"[tier1-coverage] failed: missing coverage XML at {xml_path}"
        return 0, f"[tier1-coverage] skipped: missing coverage XML at {xml_path}"

    specs = TIER1_DOMAIN_SPECS if domain_specs is None else domain_specs
    active_floors = TIER1_MODULE_RATCHET_FLOORS if ratchet_floors is None else ratchet_floors
    try:
        tree = ET.parse(xml_path)
    except (ET.ParseError, OSError) as exc:
        return 1, f"[tier1-coverage] failed: corrupt coverage XML at {xml_path}: {exc}"
    root = tree.getroot()
    if root.tag != "coverage":
        return (
            1,
            f"[tier1-coverage] failed: corrupt coverage XML at {xml_path}: "
            f"unexpected root tag <{root.tag}>",
        )
    by_domain: dict[str, dict[str, Tier1ModuleCoverage]] = {domain: {} for domain in specs}

    for cls_elem in root.findall(".//class"):
        filename = cls_elem.attrib.get("filename", "")
        if not filename:
            continue
        domain = match_tier1_domain(filename, domain_specs=specs)
        if domain is None:
            continue
        normalized = filename.replace("\\", "/")
        line_pct = _parse_rate_percent(cls_elem.attrib.get("line-rate")) or 0.0
        branch_pct = _parse_rate_percent(cls_elem.attrib.get("branch-rate"))
        effective_branch = line_pct if branch_pct is None else branch_pct
        by_domain[domain][normalized] = Tier1ModuleCoverage(
            filename=normalized,
            branch_percent=effective_branch,
            line_percent=line_pct,
        )

    touched_norm: frozenset[str] | None = (
        frozenset(norm for p in touched_files if (norm := normalize_rel_posix_path(p)))
        if touched_files is not None
        else None
    )
    touched_tier1_count = (
        sum(
            1
            for domain_mods in by_domain.values()
            for mod in domain_mods.values()
            if _is_touched_module(mod.filename, touched_norm)
        )
        if touched_norm is not None
        else 0
    )
    scope_note = (
        f", scope=touched-only, touched_tier1={touched_tier1_count}"
        if touched_norm is not None
        else ""
    )

    effective_abs_floor = min(absolute_module_floor, target_percent)
    lines: list[str] = [
        f"[tier1-coverage] target>={target_percent:.1f}% "
        f"absolute_module_floor>={effective_abs_floor:.1f}% "
        f"(enforce={','.join(sorted(enforce_domains)) or 'none (report-only)'}{scope_note})"
    ]
    failed = False
    for domain in specs:
        modules = sorted(by_domain[domain].values(), key=lambda m: m.filename)
        enforced = domain in enforce_domains
        mode_tag = "ENFORCE" if enforced else "REPORT-ONLY"
        if not modules:
            lines.append(f"  - {domain} [{mode_tag}]: 0 matched modules")
            continue
        mean_branch = sum(m.branch_percent for m in modules) / len(modules)
        min_mod = min(modules, key=lambda m: m.branch_percent)

        hard_failures: list[tuple[Tier1ModuleCoverage, float, str | None, bool]] = []
        ratcheted_gaps: list[tuple[Tier1ModuleCoverage, float, str]] = []
        below_target_count = 0
        below_abs_floor_count = 0
        for mod in modules:
            req_floor, note, _ = _resolve_module_floor(
                mod.filename,
                target_percent=target_percent,
                ratchet_floors=active_floors,
                absolute_module_floor=effective_abs_floor,
            )
            if mod.branch_percent < target_percent:
                below_target_count += 1
            if mod.branch_percent < effective_abs_floor:
                below_abs_floor_count += 1
            if enforced:
                if touched_norm is not None and not _is_touched_module(mod.filename, touched_norm):
                    continue
                if mod.branch_percent < req_floor:
                    hard_failures.append(
                        (mod, req_floor, note, mod.branch_percent < effective_abs_floor)
                    )
                elif note is not None and mod.branch_percent < target_percent:
                    ratcheted_gaps.append((mod, req_floor, note))
            elif mod.branch_percent < target_percent:
                hard_failures.append(
                    (mod, target_percent, note, mod.branch_percent < effective_abs_floor)
                )

        status = "PASS"
        if enforced and hard_failures:
            status = "FAIL"
            failed = True
        elif not enforced and hard_failures:
            status = "BELOW_TARGET"

        lines.append(
            f"  - {domain} [{mode_tag}] {status}: modules={len(modules)}, "
            f"mean_branch={mean_branch:.1f}%, min_branch={min_mod.branch_percent:.1f}% "
            f"({min_mod.filename}), below_floor={len(hard_failures) if enforced else 0}, "
            f"below_abs_floor={below_abs_floor_count}, below_target={below_target_count}"
        )
        for mod, req_floor, note, below_abs in hard_failures:
            if enforced:
                note_suffix = f" [{note}]" if note else ""
                abs_suffix = (
                    f" [below absolute per-module floor {effective_abs_floor:.1f}%]"
                    if below_abs
                    else ""
                )
                lines.append(
                    f"      * [FAIL]{note_suffix} {mod.filename}: "
                    f"branch={mod.branch_percent:.1f}% < floor={req_floor:.1f}% "
                    f"(line={mod.line_percent:.1f}%){abs_suffix}"
                )
            else:
                lines.append(
                    f"      * {mod.filename}: branch={mod.branch_percent:.1f}% "
                    f"(line={mod.line_percent:.1f}%)"
                )
        for mod, req_floor, note in ratcheted_gaps:
            gap = target_percent - mod.branch_percent
            lines.append(
                f"      ~ [RATCHET:{note}] {mod.filename}: "
                f"branch={mod.branch_percent:.1f}% (floor={req_floor:.1f}%, "
                f"gap to {target_percent:.1f}%: -{gap:.1f}pp, line={mod.line_percent:.1f}%)"
            )

    return (1 if failed else 0), "\n".join(lines)
