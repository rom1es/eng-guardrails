"""Unit tests for workflow schema, BMAD template rendering, `eng-sync`, and wheel assets."""

from __future__ import annotations

import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from eng_guardrails.core.bmad_render import render_bmad_bundle
from eng_guardrails.core.guardrails_config import load_guardrails_config
from eng_guardrails.core.ide_sync import MANIFEST_REL, run_sync

PKG_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = PKG_ROOT / "bmad-module" / "templates"


def _init_git(repo: Path, *, gitignore: str = "") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.invalid"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Sync Test"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    if gitignore:
        (repo / ".gitignore").write_text(gitignore, encoding="utf-8")


def _rich_config_toml(*, commit_tlr: bool = False) -> str:
    flag = "true" if commit_tlr else "false"
    return (
        'stack = "python-ts"\n'
        "diff_cover_min = 85\n\n"
        "[architecture]\n"
        'lens_id = "arch-custom"\n'
        'lens_name = "Custom Architecture Review (pro)"\n'
        'doc_path = "docs/architecture/SPINE.md"\n'
        'dag_rule = "kernel <- core <- adapters <- api"\n'
        'security_invariants = ["tenant/RBAC guards", "SQL reversibility"]\n'
        'rule_prefix = "R-ARCH-*"\n'
        'layer_docs = ["AGENTS.md"]\n\n'
        "[closure]\n"
        'tlr_dir = "_bmad-output/reports"\n'
        'tlr_index_file = "docs/reports/README.md"\n'
        f"commit_tlr = {flag}\n"
        'generated_commit_files = ["apps/web/src/generated/manifest.ts", "docs/index.html"]\n'
        'ticket_root = "_bmad-output"\n\n'
        "[[closure.post_tlr_steps]]\n"
        'name = "docs-check"\n'
        'command = ["{python}", "scripts/check_docs.py"]\n\n'
        "[[review.extra_lenses]]\n"
        'code = "ui-alignment"\n'
        'name = "UI Alignment Checklist (quick)"\n'
        'applies_to = "code"\n'
        'when = "Any UI diff."\n'
        'checklist = ["Routes registered in shell", "Scroll chain uses min-h-0 flex-1"]\n\n'
        "[ide]\n"
        'cli_prefix = ""\n\n'
        "[[ide.project_skills]]\n"
        'name = "ds-bridge"\n'
        'description = "Sync design system tokens."\n'
        'doc_path = "docs/design-system/workflow.md"\n'
        'commands = ["pnpm ds:check", "pnpm ds:drift"]\n'
    )


def test_workflow_schema_parsing_and_deep_merge(tmp_path: Path) -> None:
    (tmp_path / "_bmad" / "custom").mkdir(parents=True)
    (tmp_path / "_bmad" / "custom" / "eng-guardrails.toml").write_text(
        '[architecture]\ndoc_path = "docs/base.md"\nrule_prefix = "R-BASE-*"\n',
        encoding="utf-8",
    )
    (tmp_path / ".guardrails.toml").write_text(_rich_config_toml(commit_tlr=True), encoding="utf-8")
    cfg = load_guardrails_config(tmp_path)
    assert cfg.architecture.lens_id == "arch-custom"
    assert cfg.architecture.dag_rule == "kernel <- core <- adapters <- api"
    assert cfg.closure.commit_tlr is True
    assert cfg.closure.tlr_dir == "_bmad-output/reports"
    assert len(cfg.closure.post_tlr_steps) == 1
    assert cfg.review.extra_lenses[0].code == "ui-alignment"
    assert cfg.ide.project_skills[0].name == "ds-bridge"


def test_render_bmad_bundle_minimal_and_rich_valid_toml(tmp_path: Path) -> None:
    minimal = load_guardrails_config(tmp_path)
    min_bundle = render_bmad_bundle(minimal, TEMPLATES_DIR)
    assert len(min_bundle) == 8
    for rel, text in min_bundle.items():
        if rel.endswith(".toml"):
            tomllib.loads(text)
    assert "fixer-guard" in min_bundle["rules.toml"]
    assert "stage-diff" in min_bundle["rules.toml"]
    assert "100k" in min_bundle["rules.toml"]
    assert "<= 12 turns" in min_bundle["rules.toml"]
    assert "NotificationTimeoutSeconds" in min_bundle["bmad-build.toml"]
    assert "ENG_GUARDRAILS_TRANSCRIPTS_DIR" in min_bundle["bmad-build.toml"]
    assert "ENG_GUARDRAILS_BUDGET_MAX_UNIT_TEST_S" in min_bundle["bmad-agent-dev.toml"]
    assert "scripts/agent_check.py" not in min_bundle["rules.toml"]
    assert "eng-check stage-diff" in min_bundle["rules.toml"]

    # BMAD v7.3.0 schema contracts
    dev_toml = tomllib.loads(min_bundle["bmad-agent-dev.toml"])
    assert "unattended_before" not in min_bundle["bmad-agent-dev.toml"]
    assert "unattended_worker" not in min_bundle["bmad-agent-dev.toml"]
    dev_facts = "\n".join(dev_toml["agent"]["persistent_facts"])
    assert "100k-120k" in dev_facts
    assert "40-45" in dev_facts
    assert "<= 2" in dev_facts
    assert "ENG_GUARDRAILS_BUDGET_MAX_UNIT_TEST_S" in dev_facts
    assert "9a" in dev_facts and "9d" in dev_facts
    assert dev_toml["workflow"]["review"] == "medium"
    assert dev_toml["workflow"]["commit"] == "local"
    assert "close-story" in dev_toml["workflow"]["on_complete"]

    cr_toml = tomllib.loads(min_bundle["bmad-code-review.toml"])
    assert "thorough_lenses" not in min_bundle["bmad-code-review.toml"]
    assert cr_toml["workflow"]["review"] == "high"
    assert [lens["id"] for lens in cr_toml["workflow"]["medium_lenses"]] == ["two-pass"]
    assert [lens["id"] for lens in cr_toml["workflow"]["high_lenses"]] == ["intent-alignment"]

    rules_toml = tomllib.loads(min_bundle["rules.toml"])
    rules_by_id = {rule["id"]: rule for rule in rules_toml["rules"]}
    build_rule = rules_by_id["eg-build-review-lenses-and-routing"]
    assert build_rule["match"] == ["bmad-build", "bmad-build-auto"]
    assert "quick_lenses" in build_rule["workflow"]
    assert "thorough_lenses" in build_rule["workflow"]
    cr_rule = rules_by_id["eg-code-review-lenses-and-routing"]
    assert cr_rule["match"] == ["bmad-code-review"]
    assert "high_lenses" in cr_rule["workflow"]
    assert "quick_lenses" not in cr_rule["workflow"]
    assert "thorough_lenses" not in cr_rule["workflow"]

    rich_dir = tmp_path / "rich"
    rich_dir.mkdir()
    (rich_dir / ".guardrails.toml").write_text(
        _rich_config_toml(commit_tlr=False), encoding="utf-8"
    )
    rich_cfg = load_guardrails_config(rich_dir)
    rich_bundle = render_bmad_bundle(rich_cfg, TEMPLATES_DIR, cli_prefix="uvx eng-guardrails")
    for rel, text in rich_bundle.items():
        if rel.endswith(".toml"):
            tomllib.loads(text)
    assert "arch-custom" in rich_bundle["rules.toml"]
    assert "ui-alignment" in rich_bundle["bmad-review.toml"]
    assert "uvx eng-guardrails eng-check stage-diff" in rich_bundle["rules.toml"]
    assert "do NOT `git add` the local/gitignored report" in rich_bundle["bmad-build.toml"]
    assert "apps/web/src/generated/manifest.ts" in rich_bundle["bmad-build.toml"]

    (rich_dir / ".guardrails.toml").write_text(_rich_config_toml(commit_tlr=True), encoding="utf-8")
    commit_bundle = render_bmad_bundle(load_guardrails_config(rich_dir), TEMPLATES_DIR)
    assert (
        "git add <generated_tlr_path> `docs/reports/README.md`" in commit_bundle["bmad-build.toml"]
    )


def test_eng_sync_gitignore_guard_preservation_check_and_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. Fail-closed on unignored git repo
    unignored = tmp_path / "unignored"
    _init_git(unignored)
    rc = run_sync(unignored, include_bmad=True)
    assert rc == 1
    assert "not gitignored" in capsys.readouterr().err
    assert not (unignored / ".agents").exists()
    assert not (unignored / "_bmad").exists()

    # 2. --allow-tracked warns and proceeds
    rc_allow = run_sync(unignored, include_bmad=True, allow_tracked=True)
    assert rc_allow == 0
    assert "WARN [eng-sync]: target(s) not gitignored" in capsys.readouterr().out
    assert (unignored / ".agents" / "skills" / "bugfix" / "SKILL.md").is_file()

    # 3. Gitignored repo stays 100% clean and preserves upstream files + *.user.toml
    repo = tmp_path / "ignored"
    _init_git(repo, gitignore=".agents/\n_bmad/\n.agent_check/\n")
    (repo / ".guardrails.toml").write_text(_rich_config_toml(commit_tlr=False), encoding="utf-8")
    upstream_skill = repo / ".agents" / "skills" / "bmad-build" / "SKILL.md"
    upstream_skill.parent.mkdir(parents=True)
    upstream_skill.write_text("---\nname: bmad-build\n---\nupstream\n", encoding="utf-8")
    bmad_cfg = repo / "_bmad" / "config.toml"
    bmad_cfg.parent.mkdir(parents=True)
    bmad_cfg.write_text("[core]\nstandalone = true\n", encoding="utf-8")
    user_override = repo / "_bmad" / "custom" / "personal.user.toml"
    user_override.parent.mkdir(parents=True)
    user_override.write_text('[core]\nowner = "local"\n', encoding="utf-8")

    assert run_sync(repo, include_bmad=True) == 0
    assert (repo / ".agents" / "skills" / "ds-bridge" / "SKILL.md").is_file()
    assert (repo / ".agents" / "skills" / "bmod-eng-guardrails" / "bmod.toml").is_file()
    assert (repo / "_bmad" / "custom" / "rules.toml").is_file()
    assert (repo / "_bmad" / "custom" / "playbooks" / "GOVERNANCE-SSOT.md").is_file()
    assert (repo / MANIFEST_REL).is_file()
    status = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert status.strip() == "?? .gitignore\n?? .guardrails.toml" or ".agents" not in status
    assert "_bmad" not in status

    # --check passes when up to date, fails on drift
    assert run_sync(repo, include_bmad=True, check=True) == 0
    rules_path = repo / "_bmad" / "custom" / "rules.toml"
    rules_path.write_text(rules_path.read_text(encoding="utf-8") + "\n# drift\n", encoding="utf-8")
    assert run_sync(repo, include_bmad=True, check=True) == 1

    # --clean removes ONLY manifest-owned files
    assert run_sync(repo, clean=True) == 0
    assert not rules_path.exists()
    assert not (repo / ".agents" / "skills" / "bugfix" / "SKILL.md").exists()
    assert upstream_skill.is_file()
    assert bmad_cfg.is_file()
    assert user_override.is_file()


def test_wheel_packages_single_source_assets_and_runs_eng_sync(tmp_path: Path) -> None:
    """Built wheel must bundle root `skills/` and `bmad-module/` without repo duplication."""
    assert not (PKG_ROOT / "src" / "eng_guardrails" / "_bundled_skills").exists()
    assert not (PKG_ROOT / "src" / "eng_guardrails" / "_bundled_bmad").exists()
    if shutil.which("uv") is None:
        pytest.skip("uv not available on PATH")

    dist_dir = tmp_path / "dist"
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(dist_dir)],
        cwd=PKG_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    wheels = list(dist_dir.glob("*.whl"))
    assert len(wheels) == 1

    venv_dir = tmp_path / "wheel-venv"
    subprocess.run(["uv", "venv", str(venv_dir)], check=True, capture_output=True, text=True)
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(venv_dir / "bin" / "python"),
            "--no-deps",
            str(wheels[0]),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    target = tmp_path / "consumer"
    _init_git(target, gitignore=".agents/\n_bmad/\n.agent_check/\n")
    (target / ".guardrails.toml").write_text(_rich_config_toml(commit_tlr=False), encoding="utf-8")
    eng_sync_bin = str(venv_dir / "bin" / "eng-sync")
    proc = subprocess.run(
        [eng_sync_bin, "--root", str(target), "--ide", "antigravity", "--bmad"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    finops_ref = (
        target / ".agents" / "skills" / "finops-audit" / "references" / "audit-report-template.md"
    )
    epic_ref = (
        target / ".agents" / "skills" / "run-epic" / "references" / "epic-run-workflow-template.md"
    )
    assert finops_ref.is_file()
    assert epic_ref.is_file()
    assert (target / "_bmad" / "custom" / "bmad-review.toml").is_file()
    chk = subprocess.run(
        [eng_sync_bin, "--root", str(target), "--ide", "antigravity", "--bmad", "--check"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert chk.returncode == 0, chk.stderr or chk.stdout
