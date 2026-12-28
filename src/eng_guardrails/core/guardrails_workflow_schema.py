"""Declarative workflow, architecture, closure, review, and IDE skill config dataclasses."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ArchitectureConfig:
    """Configurable architecture and security review lens parameters."""

    lens_id: str = "arch-review"
    lens_name: str = "Architecture & Security Review (pro)"
    doc_path: str = ""
    dag_rule: str = ""
    security_invariants: tuple[str, ...] = ()
    rule_prefix: str = ""
    layer_docs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ExtraCheckSpec:
    """Declarative static, pre-merge, or post-report extension command."""

    name: str
    command: tuple[str, ...]
    required_path: str | None = None
    trigger_prefixes: tuple[str, ...] = ()
    timeout_s: int = 120


@dataclass(frozen=True, slots=True)
class ClosureConfig:
    """Declarative closure, report output, and post-report hook configuration."""

    tlr_dir: str = "docs/implementation-artifacts/tech-lead-reports"
    tlr_index_file: str = ""
    commit_tlr: bool = False
    generated_commit_files: tuple[str, ...] = ()
    ticket_root: str = "_bmad-output"
    post_tlr_steps: tuple[ExtraCheckSpec, ...] = ()


@dataclass(frozen=True, slots=True)
class ReviewLensSpec:
    """Project-defined additional review lens appended to rendered review overrides."""

    code: str
    name: str
    applies_to: str = "code"
    when: str = ""
    checklist: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ReviewConfig:
    """Declarative extra review lenses configuration."""

    extra_lenses: tuple[ReviewLensSpec, ...] = ()


@dataclass(frozen=True, slots=True)
class ProjectSkillSpec:
    """Purely declarative project skill stub pointing to repository docs and commands."""

    name: str
    description: str
    doc_path: str = ""
    commands: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class IdeConfig:
    """CLI rendering prefix and declarative project skill stubs."""

    cli_prefix: str = ""
    project_skills: tuple[ProjectSkillSpec, ...] = ()


def _c_str(raw: Any, default: str = "") -> str:
    return raw.strip() if isinstance(raw, str) and raw.strip() else default


def _c_tuple(raw: Any) -> tuple[str, ...]:
    if isinstance(raw, (list, tuple)):
        return tuple(str(x).strip() for x in raw if str(x).strip())
    return ()


def coerce_bool(raw: Any, default: bool) -> bool:
    """Coerce a boolean TOML value without accepting arbitrary strings."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        low = raw.strip().lower()
        if low == "true":
            return True
        if low == "false":
            return False
    return default


def coerce_extra_checks(raw: Any) -> tuple[ExtraCheckSpec, ...]:
    """Coerce declarative check specification tables."""
    if not isinstance(raw, (list, tuple)):
        return ()
    specs: list[ExtraCheckSpec] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        name = _c_str(item.get("name"))
        cmd = _c_tuple(item.get("command"))
        if not name or not cmd:
            continue
        req_raw = _c_str(item.get("required_path"))
        timeout_raw = item.get("timeout_s")
        timeout_s = (
            int(timeout_raw)
            if isinstance(timeout_raw, int) and not isinstance(timeout_raw, bool)
            else 120
        )
        specs.append(
            ExtraCheckSpec(
                name=name,
                command=cmd,
                required_path=req_raw or None,
                trigger_prefixes=_c_tuple(item.get("trigger_prefixes")),
                timeout_s=max(1, timeout_s),
            )
        )
    return tuple(specs)


def coerce_architecture_config(raw: Any) -> ArchitectureConfig:
    """Coerce `[architecture]` TOML table into `ArchitectureConfig`."""
    d = ArchitectureConfig()
    if not isinstance(raw, Mapping):
        return d
    return ArchitectureConfig(
        lens_id=_c_str(raw.get("lens_id"), d.lens_id),
        lens_name=_c_str(raw.get("lens_name"), d.lens_name),
        doc_path=_c_str(raw.get("doc_path")),
        dag_rule=_c_str(raw.get("dag_rule")),
        security_invariants=_c_tuple(raw.get("security_invariants")),
        rule_prefix=_c_str(raw.get("rule_prefix")),
        layer_docs=_c_tuple(raw.get("layer_docs")),
    )


def coerce_closure_config(raw: Any) -> ClosureConfig:
    """Coerce `[closure]` TOML table into `ClosureConfig`."""
    d = ClosureConfig()
    if not isinstance(raw, Mapping):
        return d
    return ClosureConfig(
        tlr_dir=_c_str(raw.get("tlr_dir"), d.tlr_dir),
        tlr_index_file=_c_str(raw.get("tlr_index_file")),
        commit_tlr=coerce_bool(raw.get("commit_tlr"), d.commit_tlr),
        generated_commit_files=_c_tuple(raw.get("generated_commit_files")),
        ticket_root=_c_str(raw.get("ticket_root"), d.ticket_root),
        post_tlr_steps=coerce_extra_checks(raw.get("post_tlr_steps")),
    )


def coerce_review_config(raw: Any) -> ReviewConfig:
    """Coerce `[review]` TOML table into `ReviewConfig`."""
    if not isinstance(raw, Mapping):
        return ReviewConfig()
    raw_lenses = raw.get("extra_lenses")
    if not isinstance(raw_lenses, (list, tuple)):
        return ReviewConfig()
    lenses: list[ReviewLensSpec] = []
    for item in raw_lenses:
        if not isinstance(item, Mapping):
            continue
        code = _c_str(item.get("code"))
        name = _c_str(item.get("name"))
        if not code or not name:
            continue
        lenses.append(
            ReviewLensSpec(
                code=code,
                name=name,
                applies_to=_c_str(item.get("applies_to"), "code"),
                when=_c_str(item.get("when")),
                checklist=_c_tuple(item.get("checklist")),
            )
        )
    return ReviewConfig(extra_lenses=tuple(lenses))


def coerce_ide_config(raw: Any) -> IdeConfig:
    """Coerce `[ide]` TOML table into `IdeConfig`."""
    if not isinstance(raw, Mapping):
        return IdeConfig()
    raw_skills = raw.get("project_skills")
    skills: list[ProjectSkillSpec] = []
    if isinstance(raw_skills, (list, tuple)):
        for item in raw_skills:
            if not isinstance(item, Mapping):
                continue
            name = _c_str(item.get("name"))
            description = _c_str(item.get("description"))
            if not name or not description:
                continue
            skills.append(
                ProjectSkillSpec(
                    name=name,
                    description=description,
                    doc_path=_c_str(item.get("doc_path")),
                    commands=_c_tuple(item.get("commands")),
                )
            )
    return IdeConfig(
        cli_prefix=_c_str(raw.get("cli_prefix")),
        project_skills=tuple(skills),
    )
