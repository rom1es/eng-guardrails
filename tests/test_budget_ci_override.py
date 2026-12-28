"""Unit tests for `budgets.py` & `agent_check.py` CI per-test budget cap overrides."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import eng_guardrails.core.agent_check as agent_check
import eng_guardrails.core.budgets as budgets
from eng_guardrails.core.budgets import (
    BUDGET_MAX_UNIT_TEST_ENV,
    check_raw_suite_budget,
    load_budget_config,
    parse_slow_unit_tests,
    run_stage_budget,
)
from eng_guardrails.core.env import ToolchainEnv
from eng_guardrails.core.runner_exec import CommandResult


def _init_budget_repo(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir(parents=True, exist_ok=True)
    cfg = {
        "raw_suite_budgets_s": {"tests/unit": 120.0, "evals_security_contract": 45.0},
        "max_unit_test_duration_s": 1.0,
        "slow_unit_test_allowlist": [],
    }
    (tmp_path / "scripts" / "test_budgets.json").write_text(json.dumps(cfg), encoding="utf-8")


def test_budget_override_precedence_cli_gt_env_gt_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _init_budget_repo(tmp_path)
    monkeypatch.delenv(BUDGET_MAX_UNIT_TEST_ENV, raising=False)
    assert load_budget_config(tmp_path).max_unit_test_s == 1.0
    monkeypatch.setenv(BUDGET_MAX_UNIT_TEST_ENV, "2.5")
    assert load_budget_config(tmp_path).max_unit_test_s == 2.5
    cfg = load_budget_config(tmp_path, max_unit_test_s_override=3.25)
    assert cfg.max_unit_test_s == 3.25
    assert check_raw_suite_budget("tests/unit", 10.0, config=cfg)[0] is True
    assert check_raw_suite_budget("tests/unit", 125.0, config=cfg)[0] is False


@pytest.mark.parametrize("bad_env", ["0", "-1.5", "not-a-number", "nan", "inf"])
def test_budget_rejects_invalid_env_override_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_env: str
) -> None:
    _init_budget_repo(tmp_path)
    monkeypatch.setenv(BUDGET_MAX_UNIT_TEST_ENV, bad_env)
    with pytest.raises(ValueError, match=BUDGET_MAX_UNIT_TEST_ENV):
        load_budget_config(tmp_path)


@pytest.mark.parametrize("bad_cli", [0.0, -0.5, float("nan"), float("inf")])
def test_budget_cli_rejects_non_positive_or_non_finite_override(
    capsys: pytest.CaptureFixture[str], bad_cli: float
) -> None:
    rc = agent_check.main(["budget", "--max-unit-test-s", str(bad_cli)])
    assert rc == 1
    assert "FAIL [agent_check]:" in capsys.readouterr().err


def test_budget_cli_forwards_max_unit_test_s_and_junit_filtering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[float | None] = []

    def _fake_run(_env: object, *, max_unit_test_s: float | None = None) -> int:
        captured.append(max_unit_test_s)
        return 0

    monkeypatch.setattr(agent_check, "run_stage_budget", _fake_run)
    assert agent_check.main(["budget", "--max-unit-test-s", "2.5"]) == 0
    assert captured == [2.5]
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite><testcase classname="tests.unit.a" name="test_ok" time="1.80"/>'
        '<testcase classname="tests.unit.a" name="test_too_slow" time="2.80"/></testsuite>',
        encoding="utf-8",
    )
    assert parse_slow_unit_tests(junit, max_duration_s=2.5) == [
        ("tests.unit.a::test_too_slow", 2.8)
    ]


def test_run_stage_budget_enforces_default_and_override_slow_unit_test_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _init_budget_repo(tmp_path)
    monkeypatch.delenv(BUDGET_MAX_UNIT_TEST_ENV, raising=False)

    def _fake_run_cmd(
        cmd: list[str], cwd: Path, env: dict[str, str], *, timeout_s: float = 300.0
    ) -> CommandResult:
        _ = cwd, env, timeout_s
        for arg in cmd:
            if arg.startswith("--junitxml="):
                Path(arg.split("=", 1)[1]).write_text(
                    '<testsuite><testcase classname="tests.unit.a" '
                    'name="test_slow" time="1.80"/></testsuite>',
                    encoding="utf-8",
                )
        return CommandResult(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(budgets, "run_cmd", _fake_run_cmd)
    env_info = ToolchainEnv(
        repo_root=tmp_path,
        venv_dir=tmp_path / ".venv",
        python_bin=tmp_path / ".venv" / "bin" / "python",
        ruff_bin=tmp_path / ".venv" / "bin" / "ruff",
        mypy_bin=tmp_path / ".venv" / "bin" / "mypy",
        lint_imports_bin=tmp_path / ".venv" / "bin" / "lint-imports",
        pnpm_bin="pnpm",
        node_bin="node",
        pythonpath=str(tmp_path),
    )
    assert run_stage_budget(env_info, max_unit_test_s=2.5) == 0
    assert run_stage_budget(env_info) == 1


def test_budget_scoped_tooling_unit_test_cap_and_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "scripts").mkdir(parents=True, exist_ok=True)
    cfg_path = tmp_path / "scripts" / "test_budgets.json"
    cfg_path.write_text(
        json.dumps(
            {
                "raw_suite_budgets_s": {"tests/unit": 120.0, "evals_security_contract": 45.0},
                "max_unit_test_duration_s": 1.0,
                "max_tooling_unit_test_duration_s": 2.5,
                "slow_unit_test_allowlist": [],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv(BUDGET_MAX_UNIT_TEST_ENV, raising=False)
    loaded = load_budget_config(tmp_path)
    assert loaded.max_unit_test_s == 1.0
    assert loaded.max_tooling_unit_test_s == 2.5

    # Precedence: max(max_unit_test_s, tooling_max_duration_s)
    junit = tmp_path / "scoped.xml"
    junit.write_text(
        "<testsuite>"
        '<testcase classname="tests.unit.tooling.test_a" name="test_tool_ok" time="1.45"/>'
        '<testcase classname="tests.unit.tooling.test_a" name="test_tool_slow" time="2.60"/>'
        '<testcase classname="tests.unit.tooling_fake.test_b" name="test_prefix" time="1.02"/>'
        '<testcase classname="tests.unit.core.test_c" name="test_core_slow" time="1.02"/>'
        "</testsuite>",
        encoding="utf-8",
    )
    assert parse_slow_unit_tests(junit, max_duration_s=1.0, tooling_max_duration_s=2.5) == [
        ("tests.unit.tooling.test_a::test_tool_slow", 2.6),
        ("tests.unit.core.test_c::test_core_slow", 1.02),
        ("tests.unit.tooling_fake.test_b::test_prefix", 1.02),
    ]
    assert parse_slow_unit_tests(junit, max_duration_s=3.0, tooling_max_duration_s=2.5) == []

    # Invalid tooling cap values raise ValueError
    for bad in (0, -1.0, "nan", "inf", True, "bad"):
        cfg_path.write_text(
            json.dumps(
                {
                    "raw_suite_budgets_s": {"tests/unit": 120.0, "evals_security_contract": 45.0},
                    "max_unit_test_duration_s": 1.0,
                    "max_tooling_unit_test_duration_s": bad,
                    "slow_unit_test_allowlist": [],
                }
            ),
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="max_tooling_unit_test_duration_s"):
            load_budget_config(tmp_path)
    with pytest.raises(ValueError, match="tooling_max_duration_s"):
        parse_slow_unit_tests(junit, max_duration_s=1.0, tooling_max_duration_s=0.0)

    # End-to-end run_stage_budget: tooling 1.45s passes while core 1.02s fails
    cfg_path.write_text(
        json.dumps(
            {
                "raw_suite_budgets_s": {"tests/unit": 120.0, "evals_security_contract": 45.0},
                "max_unit_test_duration_s": 1.0,
                "max_tooling_unit_test_duration_s": 2.5,
                "slow_unit_test_allowlist": [],
            }
        ),
        encoding="utf-8",
    )
    xml_body = [
        '<testsuite><testcase classname="tests.unit.tooling.test_t" name="test_ok" time="1.45"/>'
        "</testsuite>"
    ]

    def _fake_cmd(
        cmd: list[str], cwd: Path, env: dict[str, str], *, timeout_s: float = 300.0
    ) -> CommandResult:
        _ = cwd, env, timeout_s
        for arg in cmd:
            if arg.startswith("--junitxml="):
                Path(arg.split("=", 1)[1]).write_text(xml_body[0], encoding="utf-8")
        return CommandResult(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(budgets, "run_cmd", _fake_cmd)
    env_info = ToolchainEnv(
        repo_root=tmp_path,
        venv_dir=tmp_path / ".venv",
        python_bin=tmp_path / ".venv" / "bin" / "python",
        ruff_bin=tmp_path / ".venv" / "bin" / "ruff",
        mypy_bin=tmp_path / ".venv" / "bin" / "mypy",
        lint_imports_bin=tmp_path / ".venv" / "bin" / "lint-imports",
        pnpm_bin="pnpm",
        node_bin="node",
        pythonpath=str(tmp_path),
    )
    assert run_stage_budget(env_info) == 0
    xml_body[0] = (
        '<testsuite><testcase classname="tests.unit.core.test_c" name="test_slow" time="1.02"/>'
        "</testsuite>"
    )
    assert run_stage_budget(env_info) == 1


def test_run_stage_budget_strips_max_unit_test_env_from_subprocess_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _init_budget_repo(tmp_path)
    monkeypatch.setenv(BUDGET_MAX_UNIT_TEST_ENV, "2.5")
    monkeypatch.setenv("SAMPLE_BUDGET_TEST_KEEP", "1")
    captured_envs: list[dict[str, str]] = []

    def _fake_run_cmd(
        cmd: list[str], cwd: Path, env: dict[str, str], *, timeout_s: float = 300.0
    ) -> CommandResult:
        _ = cwd, timeout_s
        captured_envs.append(dict(env))
        for arg in cmd:
            if arg.startswith("--junitxml="):
                Path(arg.split("=", 1)[1]).write_text(
                    '<testsuite><testcase classname="tests.unit.a" '
                    'name="test_slow" time="1.80"/></testsuite>',
                    encoding="utf-8",
                )
        return CommandResult(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(budgets, "run_cmd", _fake_run_cmd)
    env_info = ToolchainEnv(
        repo_root=tmp_path,
        venv_dir=tmp_path / ".venv",
        python_bin=tmp_path / ".venv" / "bin" / "python",
        ruff_bin=tmp_path / ".venv" / "bin" / "ruff",
        mypy_bin=tmp_path / ".venv" / "bin" / "mypy",
        lint_imports_bin=tmp_path / ".venv" / "bin" / "lint-imports",
        pnpm_bin="pnpm",
        node_bin="node",
        pythonpath=str(tmp_path),
    )
    rc = run_stage_budget(env_info)
    assert rc == 0
    assert len(captured_envs) == 2
    assert all(BUDGET_MAX_UNIT_TEST_ENV not in env for env in captured_envs)
    assert all(env.get("SAMPLE_BUDGET_TEST_KEEP") == "1" for env in captured_envs)
    assert os.environ.get(BUDGET_MAX_UNIT_TEST_ENV) == "2.5"


def test_repo_budget_config_loads_explicit_caps(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir(parents=True, exist_ok=True)
    (tmp_path / "scripts" / "test_budgets.json").write_text(
        json.dumps(
            {
                "raw_suite_budgets_s": {"tests/unit": 120.0},
                "max_unit_test_duration_s": 2.5,
                "max_tooling_unit_test_duration_s": 2.5,
                "slow_unit_test_allowlist": [],
            }
        ),
        encoding="utf-8",
    )
    cfg = load_budget_config(tmp_path)
    assert cfg.max_unit_test_s == 2.5
    assert cfg.max_tooling_unit_test_s == 2.5


def test_resolve_junit_nodeid_handles_functions_classes_params_and_missing(tmp_path: Path) -> None:
    from eng_guardrails.core.budget_junit import resolve_junit_nodeid

    test_file = tmp_path / "tests" / "unit" / "test_sample.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("def test_ok(): pass\n", encoding="utf-8")

    assert (
        resolve_junit_nodeid(tmp_path, "tests.unit.test_sample::test_ok")
        == "tests/unit/test_sample.py::test_ok"
    )
    assert (
        resolve_junit_nodeid(tmp_path, "tests.unit.test_sample.TestSuite::test_ok[param1]")
        == "tests/unit/test_sample.py::TestSuite::test_ok[param1]"
    )
    assert resolve_junit_nodeid(tmp_path, "tests.unit.test_missing::test_ok") is None
    assert resolve_junit_nodeid(tmp_path, "no_separator") is None


def test_run_stage_budget_serial_recheck_clears_parallel_contention_and_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _init_budget_repo(tmp_path)
    test_file = tmp_path / "tests" / "unit" / "test_flaky_timing.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("def test_slow(): pass\n", encoding="utf-8")
    monkeypatch.delenv(BUDGET_MAX_UNIT_TEST_ENV, raising=False)
    env_info = ToolchainEnv(
        repo_root=tmp_path,
        venv_dir=tmp_path / ".venv",
        python_bin=tmp_path / ".venv" / "bin" / "python",
        ruff_bin=tmp_path / ".venv" / "bin" / "ruff",
        mypy_bin=tmp_path / ".venv" / "bin" / "mypy",
        lint_imports_bin=tmp_path / ".venv" / "bin" / "lint-imports",
        pnpm_bin="pnpm",
        node_bin="node",
        pythonpath=str(tmp_path),
    )

    recheck_xml_time = ["0.40"]
    recheck_rc = [0]
    calls: list[list[str]] = []

    def _fake_cmd(
        cmd: list[str], cwd: Path, env: dict[str, str], *, timeout_s: float = 300.0
    ) -> CommandResult:
        _ = cwd, env, timeout_s
        calls.append(list(cmd))
        xml_arg = next(a.split("=", 1)[1] for a in cmd if a.startswith("--junitxml="))
        if "-n" in cmd and cmd[cmd.index("-n") + 1] == "0":
            Path(xml_arg).write_text(
                '<testsuite><testcase classname="tests.unit.test_flaky_timing" '
                f'name="test_slow" time="{recheck_xml_time[0]}"/></testsuite>',
                encoding="utf-8",
            )
            return CommandResult(returncode=recheck_rc[0], stdout="", stderr="")
        if "tests/unit" in cmd:
            Path(xml_arg).write_text(
                '<testsuite><testcase classname="tests.unit.test_flaky_timing" '
                'name="test_slow" time="2.40"/></testsuite>',
                encoding="utf-8",
            )
        else:
            Path(xml_arg).write_text("<testsuite/>", encoding="utf-8")
        return CommandResult(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(budgets, "run_cmd", _fake_cmd)
    # Case 1: parallel outlier clears on serial `-n 0` recheck
    assert run_stage_budget(env_info) == 0
    assert any("-n" in c and c[c.index("-n") + 1] == "0" for c in calls)
    assert "cleared 1 parallel outlier(s) on serial recheck" in capsys.readouterr().out

    # Case 2: genuinely slow test still fails on serial `-n 0` recheck
    recheck_xml_time[0] = "1.80"
    assert run_stage_budget(env_info) == 1

    # Case 3: serial recheck nonzero exit fails closed
    recheck_xml_time[0] = "0.20"
    recheck_rc[0] = 1
    assert run_stage_budget(env_info) == 1


def test_run_stage_budget_skips_receipt_write_when_env_override_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _init_budget_repo(tmp_path)
    (tmp_path / ".git").mkdir()
    monkeypatch.setenv(BUDGET_MAX_UNIT_TEST_ENV, "3.0")
    written: list[str] = []

    def _fake_cmd(
        cmd: list[str], cwd: Path, env: dict[str, str], *, timeout_s: float = 300.0
    ) -> CommandResult:
        _ = cwd, env, timeout_s
        xml_arg = next(a.split("=", 1)[1] for a in cmd if a.startswith("--junitxml="))
        Path(xml_arg).write_text("<testsuite/>", encoding="utf-8")
        return CommandResult(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(budgets, "run_cmd", _fake_cmd)
    monkeypatch.setattr(budgets, "compute_code_digest", lambda *_a, **_kw: "deadbeef")
    monkeypatch.setattr(
        budgets, "write_receipt", lambda _root, stage, *_a, **_kw: written.append(stage)
    )
    env_info = ToolchainEnv(
        repo_root=tmp_path,
        venv_dir=tmp_path / ".venv",
        python_bin=tmp_path / ".venv" / "bin" / "python",
        ruff_bin=tmp_path / ".venv" / "bin" / "ruff",
        mypy_bin=tmp_path / ".venv" / "bin" / "mypy",
        lint_imports_bin=tmp_path / ".venv" / "bin" / "lint-imports",
        pnpm_bin="pnpm",
        node_bin="node",
        pythonpath=str(tmp_path),
    )
    assert run_stage_budget(env_info) == 0
    assert written == []
