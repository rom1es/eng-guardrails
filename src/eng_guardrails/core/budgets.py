"""Raw `--no-cov` suite wall-time budgets and per-unit-test JUnit duration checks."""

from __future__ import annotations

import json
import math
import os
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from eng_guardrails.core.budget_junit import (
    DEFAULT_MAX_UNIT_TEST_S,
    TOOLING_UNIT_TEST_PREFIX,
    _is_tooling_unit_test,
    _validate_positive_limit,
    collect_junit_test_ids,
    find_stale_allowlist_ids,
    parse_slow_unit_tests,
    resolve_junit_nodeid,
)
from eng_guardrails.core.env import ToolchainEnv
from eng_guardrails.core.guardrails_config import (
    has_configured_guardrails_key,
    load_guardrails_config,
)
from eng_guardrails.core.output import (
    FailureDigest,
    format_failure_digest,
    format_pass_line,
    format_skip_line,
    write_stage_log,
)
from eng_guardrails.core.receipts import (
    compute_code_digest,
    has_matching_receipt,
    write_receipt,
)
from eng_guardrails.core.runner_exec import PYTEST_BASE_FLAGS, run_cmd

DEFAULT_UNIT_BUDGET_S = 120.0
DEFAULT_ESC_BUDGET_S = 45.0
BUDGET_MAX_UNIT_TEST_ENV = "ENG_GUARDRAILS_BUDGET_MAX_UNIT_TEST_S"
MAX_SERIAL_RECHECK_TESTS = 15

__all__ = [
    "BUDGET_MAX_UNIT_TEST_ENV",
    "DEFAULT_ESC_BUDGET_S",
    "DEFAULT_MAX_UNIT_TEST_S",
    "DEFAULT_UNIT_BUDGET_S",
    "MAX_SERIAL_RECHECK_TESTS",
    "TOOLING_UNIT_TEST_PREFIX",
    "BudgetConfig",
    "_is_tooling_unit_test",
    "_validate_positive_limit",
    "check_raw_suite_budget",
    "find_stale_allowlist_ids",
    "load_budget_config",
    "parse_slow_unit_tests",
    "resolve_junit_nodeid",
    "resolve_max_unit_test_s",
    "run_stage_budget",
]


@dataclass(frozen=True, slots=True)
class BudgetConfig:
    """Loaded raw suite wall-time and per-test slowness thresholds."""

    unit_budget_s: float
    esc_budget_s: float
    max_unit_test_s: float
    slow_unit_allowlist: frozenset[str]
    max_tooling_unit_test_s: float | None = None


def resolve_max_unit_test_s(
    base_limit: float,
    *,
    cli_override: float | None = None,
    env: Mapping[str, str] | None = None,
) -> float:
    """Resolve `max_unit_test_s` (`cli > env > config`), failing closed on invalid caps."""
    if cli_override is not None:
        val = float(cli_override)
        if not math.isfinite(val) or val <= 0.0:
            raise ValueError(f"Invalid --max-unit-test-s value {cli_override!r}: must be > 0")
        return val
    env_map = os.environ if env is None else env
    raw_env = env_map.get(BUDGET_MAX_UNIT_TEST_ENV)
    if raw_env is not None and raw_env.strip():
        try:
            val = float(raw_env.strip())
        except ValueError as exc:
            raise ValueError(
                f"Invalid {BUDGET_MAX_UNIT_TEST_ENV}={raw_env!r}: must be a positive number"
            ) from exc
        if not math.isfinite(val) or val <= 0.0:
            raise ValueError(f"Invalid {BUDGET_MAX_UNIT_TEST_ENV}={raw_env!r}: must be > 0")
        return val
    base = float(base_limit)
    if not math.isfinite(base) or base <= 0.0:
        raise ValueError(f"Invalid configured max_unit_test_s={base_limit!r}: must be > 0")
    return base


def load_budget_config(
    repo_root: Path,
    *,
    config_path: Path | None = None,
    max_unit_test_s_override: float | None = None,
    env: Mapping[str, str] | None = None,
) -> BudgetConfig:
    """Load `scripts/test_budgets.json` and project guardrails overrides, else defaults."""
    guardrails = load_guardrails_config(repo_root, config_path=config_path)
    cfg_path = repo_root / "scripts" / "test_budgets.json"
    if not cfg_path.is_file():
        return BudgetConfig(
            unit_budget_s=DEFAULT_UNIT_BUDGET_S,
            esc_budget_s=DEFAULT_ESC_BUDGET_S,
            max_unit_test_s=resolve_max_unit_test_s(
                guardrails.max_unit_test_s,
                cli_override=max_unit_test_s_override,
                env=env,
            ),
            slow_unit_allowlist=frozenset(),
        )
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    suites = raw.get("raw_suite_budgets_s", {})
    has_guardrail_budget = config_path is not None or has_configured_guardrails_key(
        repo_root, "unit_test_budget_s"
    )
    base_max_unit_s = (
        guardrails.max_unit_test_s
        if has_guardrail_budget
        else float(raw.get("max_unit_test_duration_s", guardrails.max_unit_test_s))
    )
    max_unit_s = resolve_max_unit_test_s(
        base_max_unit_s,
        cli_override=max_unit_test_s_override,
        env=env,
    )
    max_tooling_s: float | None = None
    if "max_tooling_unit_test_duration_s" in raw:
        max_tooling_s = _validate_positive_limit(
            raw["max_tooling_unit_test_duration_s"],
            label="max_tooling_unit_test_duration_s",
        )
    return BudgetConfig(
        unit_budget_s=float(suites.get("tests/unit", DEFAULT_UNIT_BUDGET_S)),
        esc_budget_s=float(suites.get("evals_security_contract", DEFAULT_ESC_BUDGET_S)),
        max_unit_test_s=max_unit_s,
        slow_unit_allowlist=frozenset(str(x) for x in raw.get("slow_unit_test_allowlist", [])),
        max_tooling_unit_test_s=max_tooling_s,
    )


def check_raw_suite_budget(
    suite_key: str, elapsed_s: float, *, config: BudgetConfig
) -> tuple[bool, str]:
    """Validate raw `--no-cov` wall-time against configured suite ceiling."""
    limit = config.unit_budget_s if suite_key == "tests/unit" else config.esc_budget_s
    ok = elapsed_s <= limit
    status = "PASS" if ok else "FAIL"
    return ok, f"{status} [budget:{suite_key}]: {elapsed_s:.2f}s <= {limit:.2f}s"


def _reverify_slow_unit_tests_serially(
    env_info: ToolchainEnv,
    slow_hits: list[tuple[str, float]],
    *,
    sub_env: dict[str, str],
    config: BudgetConfig,
) -> tuple[list[tuple[str, float]], int]:
    """Re-run a bounded set of `-n 4` slow outliers serially (`-n 0`) to filter contention."""
    if not slow_hits or len(slow_hits) > MAX_SERIAL_RECHECK_TESTS:
        return slow_hits, 0
    resolved_pairs: list[tuple[str, float, str]] = []
    remaining: list[tuple[str, float]] = []
    for tid, dur in slow_hits:
        nodeid = resolve_junit_nodeid(env_info.repo_root, tid)
        if nodeid is None:
            remaining.append((tid, dur))
        else:
            resolved_pairs.append((tid, dur, nodeid))
    if not resolved_pairs:
        return slow_hits, 0

    with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as tmp_recheck:
        recheck_xml = Path(tmp_recheck.name)
    try:
        cmd = [
            str(env_info.python_bin),
            "-m",
            "pytest",
            *[nodeid for _, _, nodeid in resolved_pairs],
            *PYTEST_BASE_FLAGS,
            "-n",
            "0",
            f"--junitxml={recheck_xml}",
        ]
        res = run_cmd(cmd, env_info.repo_root, sub_env)
        if res.returncode != 0:
            return slow_hits, 0
        recheck_slow = {
            tid: dur
            for tid, dur in parse_slow_unit_tests(
                recheck_xml,
                max_duration_s=config.max_unit_test_s,
                tooling_max_duration_s=config.max_tooling_unit_test_s,
                allowlist=config.slow_unit_allowlist,
            )
        }
        seen_ids = collect_junit_test_ids(recheck_xml)
        cleared = 0
        for tid, orig_dur, _ in resolved_pairs:
            if tid in recheck_slow:
                remaining.append((tid, recheck_slow[tid]))
            elif tid not in seen_ids:
                remaining.append((tid, orig_dur))
            else:
                cleared += 1
        return sorted(remaining, key=lambda item: (-item[1], item[0])), cleared
    finally:
        recheck_xml.unlink(missing_ok=True)


def _run_raw_budget_suite(
    env_info: ToolchainEnv,
    *,
    suite_key: str,
    targets: list[str],
    extra_args: list[str],
    check_slow_tests: bool,
    config: BudgetConfig,
) -> tuple[int, str]:
    root = env_info.repo_root
    sub_env = env_info.subprocess_env()
    sub_env.pop(BUDGET_MAX_UNIT_TEST_ENV, None)
    t0 = time.monotonic()
    with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as tmp_xml:
        xml_path = Path(tmp_xml.name)
    try:
        cmd = [
            str(env_info.python_bin),
            "-m",
            "pytest",
            *targets,
            *PYTEST_BASE_FLAGS,
            *extra_args,
            f"--junitxml={xml_path}",
        ]
        res = run_cmd(cmd, root, sub_env)
        elapsed = time.monotonic() - t0
        if res.returncode not in (0, 5):
            combined = f"{res.stdout}\n{res.stderr}".strip()
            log_path = write_stage_log(root, f"budget-{suite_key.replace('/', '_')}", combined)
            return 1, format_failure_digest(
                FailureDigest(
                    "budget", f"{suite_key} pytest failed", elapsed, [suite_key], [], log_path
                )
            )
        ok_time, msg_time = check_raw_suite_budget(suite_key, elapsed, config=config)
        slow_hits = (
            parse_slow_unit_tests(
                xml_path,
                max_duration_s=config.max_unit_test_s,
                tooling_max_duration_s=config.max_tooling_unit_test_s,
                allowlist=config.slow_unit_allowlist,
            )
            if check_slow_tests
            else []
        )
        stale_ids = (
            find_stale_allowlist_ids(xml_path, allowlist=config.slow_unit_allowlist)
            if check_slow_tests
            else []
        )
        cleared_count = 0
        if check_slow_tests and ok_time and slow_hits:
            slow_hits, cleared_count = _reverify_slow_unit_tests_serially(
                env_info, slow_hits, sub_env=sub_env, config=config
            )
        if not ok_time or slow_hits or stale_ids:
            eff_tooling_s = (
                max(config.max_unit_test_s, config.max_tooling_unit_test_s)
                if config.max_tooling_unit_test_s is not None
                else config.max_unit_test_s
            )
            failing_ids = [msg_time] if not ok_time else []
            for tid, dur in slow_hits:
                cls = tid.split("::", 1)[0]
                cap = eff_tooling_s if _is_tooling_unit_test(cls) else config.max_unit_test_s
                failing_ids.append(f"SLOW ({dur:.2f}s > {cap:.1f}s): {tid}")
            failing_ids.extend(f"STALE_ALLOWLIST_ID: {tid}" for tid in stale_ids)
            log_path = write_stage_log(root, "budget", "\n".join(failing_ids))
            return 1, format_failure_digest(
                FailureDigest(
                    "budget", f"{suite_key} budget exceeded", elapsed, failing_ids, [], log_path
                )
            )
        if cleared_count > 0:
            msg_time = f"{msg_time} (cleared {cleared_count} parallel outlier(s) on serial recheck)"
        return 0, msg_time
    finally:
        xml_path.unlink(missing_ok=True)


def run_stage_budget(
    env_info: ToolchainEnv,
    *,
    max_unit_test_s: float | None = None,
    no_skip: bool = False,
) -> int:
    """Execute raw `--no-cov` wall-time and per-unit-test budget checks."""
    config = load_budget_config(env_info.repo_root, max_unit_test_s_override=max_unit_test_s)
    has_env_override = bool(os.environ.get(BUDGET_MAX_UNIT_TEST_ENV, "").strip())
    cacheable = (
        max_unit_test_s is None and not has_env_override and (env_info.repo_root / ".git").exists()
    )
    digest = compute_code_digest(env_info.repo_root, env_info) if cacheable else None
    if (
        digest is not None
        and not no_skip
        and has_matching_receipt(env_info.repo_root, "budget", digest)
    ):
        print(format_skip_line("budget", digest))
        return 0
    t0 = time.monotonic()
    rc_u, msg_u = _run_raw_budget_suite(
        env_info,
        suite_key="tests/unit",
        targets=["tests/unit"],
        extra_args=[
            "-n",
            "4",
            "--dist",
            "loadfile",
            "-m",
            "not contract_fuzz and not perf and not eval_live",
        ],
        check_slow_tests=True,
        config=config,
    )
    print(msg_u)
    if rc_u != 0:
        return rc_u

    rc_e, msg_e = _run_raw_budget_suite(
        env_info,
        suite_key="evals_security_contract",
        targets=["tests/evals", "tests/security", "tests/contract", "tests/conformance"],
        extra_args=[
            "-n",
            "4",
            "--dist",
            "loadfile",
            "-m",
            "not contract_fuzz and not perf and not eval_live",
        ],
        check_slow_tests=False,
        config=config,
    )
    print(msg_e)
    if rc_e != 0:
        return rc_e

    summary = (
        f"raw unit<={config.unit_budget_s:.0f}s, esc<={config.esc_budget_s:.0f}s, "
        f"unit_test<={config.max_unit_test_s:.1f}s"
    )
    if config.max_tooling_unit_test_s is not None:
        eff_tool = max(config.max_unit_test_s, config.max_tooling_unit_test_s)
        summary += f", tooling_unit_test<={eff_tool:.1f}s"
    if digest is not None:
        write_receipt(env_info.repo_root, "budget", digest, summary=summary)
    print(format_pass_line("budget", summary, time.monotonic() - t0))
    return 0
