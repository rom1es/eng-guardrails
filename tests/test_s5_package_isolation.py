"""Unit tests verifying package isolation, StackAdapter, plugin/bmad layout, and privacy."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from eng_guardrails import cli
from eng_guardrails.stacks import StackAdapter, available_stacks, get_stack_adapter

PKG_ROOT = Path(__file__).resolve().parents[1]
PKG_SRC = PKG_ROOT / "src" / "eng_guardrails"

PRIVACY_PATTERNS: dict[str, re.Pattern[str]] = {
    "legacy_mirror": re.compile("Store" + "Mirror", re.IGNORECASE),
    "home_path": re.compile("/ho" + "me/[a-zA-Z0-9_-]+"),
    "ds_bridge": re.compile("or" + "cia-ds-bridge|OR" + "CIA-DS", re.IGNORECASE),
    "config_user": re.compile("config\\.us" + "er\\.toml", re.IGNORECASE),
    "strategy_doc": re.compile("strategie-" + "agentique", re.IGNORECASE),
    "french_log": re.compile(
        r"R\u00e9p"
        + r"ertoire|Orch"
        + r"estre|Relance "
        + r"tous les outils|Dump "
        + r"consolid\u00e9"
    ),
    "legacy_td": re.compile(r"\bT-D\d+\b"),
    "wave_label": re.compile(r"\bWave\s+\d+\b", re.IGNORECASE),
    "story_label": re.compile(r"\bStory\s+\d+\b", re.IGNORECASE),
    "host_name": re.compile(r"\bOR" + r"CIA\b|or" + r"cia-full-audit-dump", re.IGNORECASE),
    "forbidden_env": re.compile("FORBIDDEN" + "_TOKENS"),
}

ALLOWED_PLUGIN_FIELDS = {
    "name",
    "description",
    "logo",
    "suggestedPrompts",
    "displayName",
    "version",
    "author",
    "homepage",
    "repository",
    "disabled",
}


def test_stack_adapter_protocol_and_registry() -> None:
    """Registered python and typescript adapters satisfy StackAdapter lazily."""
    assert set(available_stacks()) == {"python", "typescript"}
    for name in ("python", "typescript"):
        adapter = get_stack_adapter(name)
        assert isinstance(adapter, StackAdapter)
        assert adapter.name == name


def test_core_loads_without_stack_adapters_in_fresh_python() -> None:
    """Importing eng_guardrails.core modules must not load stack adapters."""
    code = (
        f"import sys; sys.path.insert(0, {str(PKG_ROOT / 'src')!r}); "
        "import eng_guardrails.core.env, eng_guardrails.core.guardrails_config, "
        "eng_guardrails.core.receipts, eng_guardrails.core.bounded_exec; "
        "loaded = [m for m in sys.modules if m.startswith('eng_guardrails.stacks')]; "
        "assert loaded == [], f'Unexpected stack imports: {loaded}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_console_entrypoints_exist_and_are_callable() -> None:
    """All 9 console entrypoints exist on `eng_guardrails.cli` and expose callable hooks."""
    for attr in (
        "eng_check",
        "eng_search",
        "eng_scout",
        "eng_finops",
        "eng_lint_tests",
        "eng_tlr",
        "eng_mutmut",
        "eng_export_context",
        "eng_sync",
    ):
        assert callable(getattr(cli, attr))


def test_no_sys_executable_or_host_scripts_imports_in_package_src() -> None:
    """Extracted package must never invoke sys.executable or import host `scripts.*`."""
    sys_exec_hits: list[str] = []
    scripts_import_hits: list[str] = []
    for path in sorted(PKG_SRC.rglob("*.py")):
        rel = path.relative_to(PKG_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and node.attr == "executable"
                and isinstance(node.value, ast.Name)
                and node.value.id == "sys"
            ):
                sys_exec_hits.append(f"{rel}:{node.lineno}")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "scripts" or alias.name.startswith("scripts."):
                        scripts_import_hits.append(f"{rel}:{node.lineno}:{alias.name}")
            if (
                isinstance(node, ast.ImportFrom)
                and node.level == 0
                and node.module
                and (node.module == "scripts" or node.module.startswith("scripts."))
            ):
                scripts_import_hits.append(f"{rel}:{node.lineno}:{node.module}")
    assert sys_exec_hits == [], f"sys.executable found in eng_guardrails: {sys_exec_hits}"
    assert scripts_import_hits == [], f"Host scripts import found: {scripts_import_hits}"


def test_plugin_manifest_and_single_canonical_skills_symlink() -> None:
    """Antigravity plugin uses valid schema and symlinks to the single canonical skills dir."""
    manifest_path = PKG_ROOT / "plugin" / "plugin.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["name"] == "eng-guardrails"
    assert set(manifest.keys()) <= ALLOWED_PLUGIN_FIELDS
    assert isinstance(manifest.get("suggestedPrompts"), list)
    assert len(manifest["suggestedPrompts"]) == 3

    plugin_skills = PKG_ROOT / "plugin" / "skills"
    assert plugin_skills.is_symlink()
    assert plugin_skills.resolve() == (PKG_ROOT / "skills").resolve()
    canonical = sorted(p.name for p in (PKG_ROOT / "skills").iterdir() if p.is_dir())
    assert canonical == ["bugfix", "export-commit-context", "finops-audit", "run-epic"]


def test_bmad_module_declares_no_duplicate_skills() -> None:
    """Thin BMAD adapter must keep `skills = []` and avoid duplicating skill files."""
    bmod = tomllib.loads((PKG_ROOT / "bmad-module" / "bmod.toml").read_text(encoding="utf-8"))
    assert bmod["bmod"]["code"] == "eng-guardrails"
    assert bmod["bmod"]["skills"] == []
    assert not (PKG_ROOT / "bmad-module" / "skills").exists()


def test_privacy_regex_scan_clean_across_package_src() -> None:
    """Zero forbidden privacy/legacy/French/host labels inside `src/eng_guardrails`."""
    violations: list[str] = []
    for path in sorted(PKG_SRC.rglob("*.py")):
        rel = path.relative_to(PKG_ROOT).as_posix()
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for label, pat in PRIVACY_PATTERNS.items():
                if pat.search(line):
                    violations.append(f"{rel}:{lineno} [{label}]: {line.strip()[:100]}")
    assert violations == [], "Privacy hits in src/eng_guardrails:\n" + "\n".join(violations[:30])
