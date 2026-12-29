"""Hermetic unit tests for bundled skills SSOT and `sync-skills` CLI."""

from __future__ import annotations

import hashlib
import importlib.resources
import json
import tomllib
from pathlib import Path
from typing import Any

import pytest

from eng_guardrails.cli import eng_check, eng_skills
from eng_guardrails.core.skills_sync import (
    MANIFEST_NAME,
    SKILLS_DEST_REL,
    collect_skill_files,
    discover_bundled_skills,
    main,
    resolve_bundled_skills_dir,
)

PKG_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_SKILLS = ("bugfix", "export-commit-context", "finops-audit", "run-epic")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_copy_creates_files_sha256_manifest_and_preserves_unmanaged_skills(
    tmp_path: Path,
) -> None:
    """Default `--copy` writes managed files + SHA-256 manifest without touching local skills."""
    dest_root = tmp_path / SKILLS_DEST_REL
    unmanaged = {
        "local-ds-sync/SKILL.md": "---\nname: local-ds-sync\n---\nlocal\n",
        "bmad-build/SKILL.md": "---\nname: bmad-build\n---\nupstream\n",
        "bmod-custom/bmod.toml": '[bmod]\ncode = "custom"\n',
    }
    for rel, content in unmanaged.items():
        path = dest_root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    rc = main(["--target", str(tmp_path)])
    assert rc == 0

    src_root = resolve_bundled_skills_dir()
    available = discover_bundled_skills(src_root)
    assert tuple(available.keys()) == EXPECTED_SKILLS

    expected_manifest_files: dict[str, str] = {}
    for skill_name, skill_dir in available.items():
        for rel, data in collect_skill_files(skill_dir).items():
            target_file = dest_root / skill_name / rel
            assert target_file.is_file()
            assert not target_file.is_symlink()
            assert target_file.read_bytes() == data
            expected_manifest_files[f"{skill_name}/{rel}"] = _sha256(data)

    assert len(expected_manifest_files) == 7
    manifest_path = dest_root / MANIFEST_NAME
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["version"] == 1
    assert manifest["mode"] == "copy"
    assert manifest["skills"] == list(EXPECTED_SKILLS)
    assert manifest["files"] == expected_manifest_files

    for rel, content in unmanaged.items():
        path = dest_root / rel
        assert path.is_file()
        assert path.read_text(encoding="utf-8") == content
        assert rel not in manifest["files"]


def test_check_passes_after_sync_and_fails_on_modified_or_missing_skill(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--check` passes when synced and exits non-zero read-only on drift or missing files."""
    dest_root = tmp_path / SKILLS_DEST_REL
    assert main(["--copy", "--target", str(tmp_path)]) == 0
    capsys.readouterr()

    assert main(["--check", "--target", str(tmp_path)]) == 0
    assert "PASS [sync-skills]" in capsys.readouterr().out

    bugfix_skill = dest_root / "bugfix" / "SKILL.md"
    drifted_text = bugfix_skill.read_text(encoding="utf-8") + "\n# local edit\n"
    bugfix_skill.write_text(drifted_text, encoding="utf-8")
    assert main(["--check", "--target", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "MODIFIED: bugfix/SKILL.md" in err
    assert bugfix_skill.read_text(encoding="utf-8") == drifted_text

    assert main(["--copy", "--target", str(tmp_path)]) == 0
    capsys.readouterr()
    report_ref = dest_root / "finops-audit" / "references" / "audit-report-template.md"
    report_ref.unlink()
    assert main(["--check", "--target", str(tmp_path)]) == 1
    assert "MISSING: finops-audit/references/audit-report-template.md" in capsys.readouterr().err

    run_epic_dir = dest_root / "run-epic"
    for child in sorted(run_epic_dir.rglob("*"), reverse=True):
        if child.is_file():
            child.unlink()
        elif child.is_dir():
            child.rmdir()
    run_epic_dir.rmdir()
    assert main(["--check", "--target", str(tmp_path)]) == 1
    assert "MISSING: run-epic/SKILL.md" in capsys.readouterr().err

    (dest_root / MANIFEST_NAME).unlink()
    assert main(["--check", "--target", str(tmp_path)]) == 1
    assert "MISSING_MANIFEST" in capsys.readouterr().err


def test_symlink_creates_valid_symlinks_and_copy_switch_does_not_mutate_source(
    tmp_path: Path,
) -> None:
    """`--symlink` links to bundled skill dirs and switching to `--copy` keeps source intact."""
    dest_root = tmp_path / SKILLS_DEST_REL
    local_skill = dest_root / "repo-local-skill" / "SKILL.md"
    local_skill.parent.mkdir(parents=True, exist_ok=True)
    local_skill.write_text("keep me\n", encoding="utf-8")

    src_root = resolve_bundled_skills_dir().resolve()
    original_bugfix = (src_root / "bugfix" / "SKILL.md").read_bytes()

    assert main(["--symlink", "--target", str(tmp_path)]) == 0
    for skill_name in EXPECTED_SKILLS:
        link = dest_root / skill_name
        assert link.is_symlink()
        assert link.resolve() == src_root / skill_name
        assert (link / "SKILL.md").is_file()

    assert main(["--check", "--target", str(tmp_path)]) == 0

    assert main(["--copy", "--target", str(tmp_path)]) == 0
    for skill_name in EXPECTED_SKILLS:
        skill_dir = dest_root / skill_name
        assert skill_dir.is_dir()
        assert not skill_dir.is_symlink()

    assert (src_root / "bugfix" / "SKILL.md").read_bytes() == original_bugfix
    assert local_skill.read_text(encoding="utf-8") == "keep me\n"


def test_skills_subset_filter_and_unknown_skill_validation(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--skills` restricts sync/check to requested subset and rejects unknown skill names."""
    dest_root = tmp_path / SKILLS_DEST_REL
    assert main(["--target", str(tmp_path), "--skills", "bugfix,finops-audit"]) == 0
    assert (dest_root / "bugfix" / "SKILL.md").is_file()
    assert (dest_root / "finops-audit" / "references" / "audit-report-template.md").is_file()
    assert not (dest_root / "run-epic").exists()
    assert not (dest_root / "export-commit-context").exists()

    assert main(["--check", "--target", str(tmp_path), "--skills", "bugfix,finops-audit"]) == 0
    assert main(["--check", "--target", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "MISSING: run-epic/SKILL.md" in err
    assert "MISSING: export-commit-context/SKILL.md" in err

    assert main(["--target", str(tmp_path), "--skills", "unknown-skill"]) == 2
    assert "Unknown skill(s): unknown-skill" in capsys.readouterr().err


def test_entrypoints_and_bundled_skills_hygiene(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify CLI entrypoints, importlib resource resolution, line caps, and content hygiene."""
    pyproject = tomllib.loads((PKG_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["scripts"]["eng-skills"] == "eng_guardrails.cli:eng_skills"

    assert eng_skills(["--target", str(tmp_path), "--skills", "bugfix"]) == 0
    assert (tmp_path / SKILLS_DEST_REL / "bugfix" / "SKILL.md").is_file()

    via_check_target = tmp_path / "via-check"
    assert eng_check(["sync-skills", "--target", str(via_check_target), "--skills", "bugfix"]) == 0
    assert (via_check_target / SKILLS_DEST_REL / "bugfix" / "SKILL.md").is_file()

    # Simulated wheel layout where importlib.resources resolves eng_guardrails/_bundled_skills.
    fake_pkg = tmp_path / "wheel_pkg"
    fake_skills = fake_pkg / "_bundled_skills"
    (fake_skills / "bugfix").mkdir(parents=True)
    (fake_skills / "bugfix" / "SKILL.md").write_text("---\nname: bugfix\n---\n", encoding="utf-8")

    def _fake_files(pkg: str) -> Any:
        if pkg == "eng_guardrails._bundled_skills":
            raise ModuleNotFoundError(pkg)
        return fake_pkg

    monkeypatch.setattr(importlib.resources, "files", _fake_files)
    assert resolve_bundled_skills_dir() == fake_skills

    # Hygiene: zero literal home paths or legacy script references; modules <= 400 lines.
    home_prefix = "/ho" + "me/"
    for skill_doc in sorted((PKG_ROOT / "skills").rglob("*.md")):
        text = skill_doc.read_text(encoding="utf-8")
        assert home_prefix not in text, f"Found host home path in {skill_doc}"
        assert "scripts/agent_check.py" not in text, f"Legacy script ref in {skill_doc}"
        assert "scripts/agent_search.py" not in text, f"Legacy script ref in {skill_doc}"

    for py_path in (
        PKG_ROOT / "src" / "eng_guardrails" / "core" / "skills_sync.py",
        PKG_ROOT / "src" / "eng_guardrails" / "core" / "agent_check.py",
    ):
        text = py_path.read_text(encoding="utf-8")
        assert home_prefix not in text, f"Found host home path in {py_path}"
        assert len(text.splitlines()) <= 400, f"{py_path.name} exceeds 400 lines"
