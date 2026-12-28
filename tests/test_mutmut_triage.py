"""Unit tests for mutmut Tier-1 survivor triage reporting (`AD17-09`)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from eng_guardrails.stacks.python import mutmut_gate
from eng_guardrails.stacks.python._mutmut_ephemeral import build_survivor_triage_report
from eng_guardrails.stacks.python.mutmut_gate import MutmutSummary, main, run_mutmut_gate

pytestmark = pytest.mark.story("AD17-09")


def _init_fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / ".venv" / "bin").mkdir(parents=True)
    (repo / ".venv" / "bin" / "python").write_text("", encoding="utf-8")
    (repo / ".venv" / "bin" / "mutmut").write_text("", encoding="utf-8")
    (repo / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    (repo / ".guardrails.toml").write_text(
        '[tier1_domain_specs]\nauth_iam = ["app_api/routers/auth.py", "app_api/routers/_auth_"]\n',
        encoding="utf-8",
    )
    for rel in ("packages/app-core", "packages/app-connectors", "apps/api", "apps/worker"):
        (repo / rel / "src").mkdir(parents=True)
        (repo / rel / "pyproject.toml").write_text(
            f"[project]\nname='{Path(rel).name}'\n", encoding="utf-8"
        )
    test_file = repo / "tests" / "unit" / "test_a.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    return repo


@pytest.mark.story("AD17-09")
def test_mutmut_triage_report_prioritizes_tier1_and_emits_on_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """REQ-24/OKR-4: Surviving mutants lead with Tier-1/Security boundaries on stdout & JSON."""
    repo = _init_fake_repo(tmp_path)
    survivors_out = repo / ".agent_check" / "survivors.json"
    triage_out = repo / ".agent_check" / "triage.json"

    def fake_run(cmd: list[str], _cwd: Path) -> subprocess.CompletedProcess[str]:
        if cmd[1] == "run":
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout=(
                "app_api.mod_b.x_helper__mutmut_1: survived\n"
                "app_api.routers.auth.x_login__mutmut_1: survived\n"
                "app_api.routers._auth_oidc_helpers.x_cb__mutmut_2: survived\n"
                "app_api.mod_b.x_helper__mutmut_2: killed\n"
            ),
            stderr="",
        )

    rc = run_mutmut_gate(
        repo,
        package_dir="apps/api",
        only_mutate=[
            "src/app_api/mod_b.py",
            "src/app_api/routers/auth.py",
            "src/app_api/routers/_auth_oidc_helpers.py",
        ],
        test_paths=["tests/unit/test_a.py"],
        write_survivors=survivors_out,
        triage_report=triage_out,
        min_score=75.0,
        run_cmd_fn=fake_run,
    )
    out = capsys.readouterr().out
    assert rc == 1 and not survivors_out.exists() and triage_out.is_file()

    triage = json.loads(triage_out.read_text("utf-8"))
    assert triage["schema_version"] == 1 and triage["passed"] is False
    assert triage["tier1_survived"] == 2 and triage["standard_survived"] == 1
    modules = triage["modules"]
    assert isinstance(modules, list)
    assert [m["risk_tier"] for m in modules] == ["tier1", "tier1", "standard"]
    assert modules[0]["tier1_domain"] == "auth_iam"
    assert modules[-1]["module"] == "app_api/mod_b.py"
    assert out.index("[TIER-1:auth_iam]") < out.index("[STANDARD]")


@pytest.mark.story("AD17-09")
def test_mutmut_triage_pass_writes_both_reports_and_directory_only_mutate_resolves(
    tmp_path: Path,
) -> None:
    """REQ-24/OKR-4: 0-survivor pass writes both JSONs; directory only_mutate does not shadow."""
    repo = _init_fake_repo(tmp_path)
    survivors_out = repo / ".agent_check" / "survivors.json"
    triage_out = repo / ".agent_check" / "triage.json"

    def fake_pass_run(cmd: list[str], _cwd: Path) -> subprocess.CompletedProcess[str]:
        out = "" if cmd[1] == "run" else "app_api.routers.auth.x_login__mutmut_1: killed\n"
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    rc = run_mutmut_gate(
        repo,
        package_dir="apps/api",
        only_mutate=["src/app_api/routers"],
        test_paths=["tests/unit/test_a.py"],
        write_survivors=survivors_out,
        triage_report=triage_out,
        run_cmd_fn=fake_pass_run,
    )
    assert rc == 0 and survivors_out.is_file() and triage_out.is_file()
    triage = json.loads(triage_out.read_text("utf-8"))
    assert triage["passed"] is True and triage["tier1_survived"] == 0 and triage["modules"] == []

    dir_triage = build_survivor_triage_report(
        package_dir="apps/api",
        only_mutate=["src/app_api/routers"],
        test_paths=["tests/unit/test_a.py"],
        summary=MutmutSummary(killed=0, survived=1),
        survivors=["app_api.routers.auth.x_login__mutmut_1"],
        new_survivors=[],
        passed=False,
        tier1_domain_specs={
            "auth_iam": ("app_api/routers/auth.py", "app_api/routers/_auth_"),
        },
    )
    assert dir_triage["tier1_survived"] == 1
    assert dir_triage["modules"] == [
        {
            "module": "app_api/routers/auth.py",
            "tier1_domain": "auth_iam",
            "risk_tier": "tier1",
            "survived": 1,
            "survivors": ["app_api.routers.auth.x_login__mutmut_1"],
        }
    ]


@pytest.mark.story("AD17-09")
def test_mutmut_triage_cli_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """REQ-24/OKR-4: Keep write_survivors_report intact and forward --triage-report."""
    repo = _init_fake_repo(tmp_path)

    captured: dict[str, object] = {}
    monkeypatch.setattr(mutmut_gate, "resolve_repo_root", lambda: repo)
    monkeypatch.setattr(mutmut_gate, "run_mutmut_gate", lambda _r, **kw: captured.update(kw) or 0)
    assert main(["--package", "apps/api", "--triage-report", ".agent_check/triage.json"]) == 0
    assert captured["triage_report"] == Path(".agent_check/triage.json")
