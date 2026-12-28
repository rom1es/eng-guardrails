"""Unit tests for custom barrel hub override precedence in impact analysis."""

from __future__ import annotations

from pathlib import Path

from eng_guardrails.core.guardrails_config import DEFAULT_BARREL_HUB_MODULES
from eng_guardrails.stacks.python.impact import select_impacted_targets


def test_default_barrel_hub_modules_empty() -> None:
    assert not DEFAULT_BARREL_HUB_MODULES


def test_custom_barrel_hub_override_remains_authoritative(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "_bmad" / "custom").mkdir(parents=True)
    (repo / "packages" / "core" / "src" / "my_core").mkdir(parents=True)
    (repo / "tests" / "unit").mkdir(parents=True)
    (repo / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\npythonpath = ["packages/core/src", "."]\n',
        encoding="utf-8",
    )
    (repo / "packages" / "core" / "src" / "my_core" / "__init__.py").write_text(
        "", encoding="utf-8"
    )
    (repo / "packages" / "core" / "src" / "my_core" / "custom_hub.py").write_text(
        "VALUE = 1\n", encoding="utf-8"
    )
    (repo / "packages" / "core" / "src" / "my_core" / "consumer.py").write_text(
        "from my_core.custom_hub import VALUE\n", encoding="utf-8"
    )
    (repo / "tests" / "unit" / "test_consumer.py").write_text(
        "from my_core.consumer import VALUE\ndef test_c(): assert VALUE == 1\n",
        encoding="utf-8",
    )
    (repo / "_bmad" / "custom" / "eng-guardrails.toml").write_text(
        'barrel_hub_modules = ["my_core.custom_hub"]\n',
        encoding="utf-8",
    )

    plan = select_impacted_targets(
        repo,
        touched_files=["packages/core/src/my_core/custom_hub.py"],
        always_run_audits=(),
    )
    assert "tests/unit/test_consumer.py" not in plan.python_tests
