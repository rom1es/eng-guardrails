"""Stdlib-only leaf helpers for FinOps audit Remediation 2 compliance and attribution."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

OVERSIZED_EXIT_PLAN_OUTPUT_THRESHOLD: int = 2_000
ANOMALY_KIND_ORDER: dict[str, int] = {
    "unrecognized_model": 0,
    "oversized_exit_plan_mode": 1,
    "other_cold_miss": 2,
    "async_task_wakeup_cold_miss": 3,
}


def build_close_story_compliance_row(close_runs: int, stories_count: int | None) -> dict[str, str]:
    """Build the FinOps compliance row for `close-story retries`, scaled by `stories_count`."""
    limit = stories_count if (stories_count is not None and stories_count > 1) else 1
    target = f"<= {limit} runs (0 retries)" if limit > 1 else "1 run (0 retries)"
    if close_runs <= 0:
        observed = "Not invoked"
        verdict = "N/A"
    elif close_runs <= limit:
        observed = f"{close_runs} runs"
        verdict = "PASS"
    else:
        excess = close_runs - limit
        observed = f"{close_runs} runs (excess={excess})"
        verdict = "WARN"
    return {
        "control": "close-story retries",
        "target": target,
        "observed": observed,
        "verdict": verdict,
    }


def build_oversized_exit_plan_anomaly(
    *,
    conv_id: str,
    step_index: int,
    output_tokens: int,
    model: str,
    tools: Sequence[str],
    threshold: int = OVERSIZED_EXIT_PLAN_OUTPUT_THRESHOLD,
) -> dict[str, Any] | None:
    """Return an `oversized_exit_plan_mode` anomaly when output tokens strictly exceed threshold."""
    if output_tokens <= threshold:
        return None
    return {
        "kind": "oversized_exit_plan_mode",
        "conv_id": conv_id,
        "step_index": step_index,
        "output_tokens": output_tokens,
        "model": model,
        "tools": list(tools[:3]),
    }


def dedup_and_cap_anomalies(
    anomalies: Sequence[Mapping[str, Any]], *, max_items: int = 3
) -> list[dict[str, Any]]:
    """Sort anomalies by deterministic priority, dedup unrecognized models, and cap the list."""
    seen_unrec: set[tuple[str, str]] = set()
    deduped: list[dict[str, Any]] = []
    for item in sorted(
        anomalies,
        key=lambda a: (
            ANOMALY_KIND_ORDER.get(str(a["kind"]), 9),
            str(a["conv_id"]),
            int(a["step_index"]),
        ),
    ):
        if item["kind"] == "unrecognized_model":
            key = (str(item["conv_id"]), str(item["model"]))
            if key in seen_unrec:
                continue
            seen_unrec.add(key)
        deduped.append(dict(item))
    return deduped[:max_items]


def sum_orchestrator_overhead_wtu(forensics: Sequence[Mapping[str, Any]]) -> float:
    """Sum total WtU across conversations flagged as `run_workflow` orchestrators."""
    return round(
        sum(float(f.get("wtu", 0.0)) for f in forensics if bool(f.get("is_workflow_orchestrator"))),
        2,
    )
