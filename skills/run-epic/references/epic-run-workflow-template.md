# Epic `run_workflow` Orchestration Template (Generic Reference)

Canonical generic reference for multi-item epic execution via `run_workflow`. Never edit upstream `.agents/skills/bmad-*` or `.agents/skills/bmod-*` files (`INV-4`); rendered project overrides live in `_bmad/custom/`.

## Mandatory Hardening Rules

1. **Fresh Closure Worker Handoff (`100k-120k` tokens or `40-45` turns) & Retry Cap:** Stop after `gate --profile post-worker --auto-format` + `stage-diff` + `quick` review when context exceeds `100k` tokens or `40` turns, and hand off `eng-check close-story` (omitting short `NotificationTimeoutSeconds` or setting `>= 600`; **hard cap `<= 2` attempts**; never escalate `ENG_GUARDRAILS_BUDGET_MAX_UNIT_TEST_S`) plus Step 9 (`9a`-`9d` separate git commands, never `&&`, never `git push`) to a dedicated fresh closure worker.
2. **Explicit Tool Hygiene:** Zero `&&` chains; use `eng-search --pattern "<regex>" --path <dir>` instead of raw `grep`/`rg`; run `eng-check gate --profile post-worker --auto-format --story-id <id>` before `close-story`.
3. **Capped `quick` Review Subagent (`<= 15-20` turns):** Stage diff via `eng-check stage-diff --base <baseline_sha>` and invoke `TypeName="research"`, `Model="flash"` anchored strictly on `.agent_check/tmp/diff-*.diff` (inspection-only; zero `&&` chains; verify paths and line bounds before `read_file`).
4. **Fail-Fast Hotfix Delegation (`Q-08` / `Q-08b`):** Delegate any hotfix to a fresh `quick` worker (`model="flash"`, `workspace="inherit"`) instead of editing inside a paused orchestrator thread.
5. **Item-Scoped Telemetry Attribution:** Record only item-scoped UUIDs in `plan_conv_id`, `exec_conv_ids`, and `close-story --conv` — never pass the shared epic orchestrator UUID.
6. **In-Workflow Epic-Done Bookkeeping:** Mark `epic-*.md` `status: done` and verify `git status --porcelain` inside `run_workflow` so the parent orchestrator stays thin (`<= 60k` context).
7. **Post-`run_workflow` Wrap-Up:** Never call `enter_plan_mode` during wrap-up and never run `close-story --help`.

## Parameterized `run_workflow` Script Skeleton

```python
EPIC_DIR = "_bmad-output/<epic-slug>"
EPIC_MD = f"{EPIC_DIR}/<epic-slug>.md"
ITEM_ORDER = ["item-1", "item-2"]
DOMAIN = "feature"
CLOSURE_TOKEN_THRESHOLD = 100_000

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "item": {"type": "string"},
        "passed": {"type": "boolean"},
        "needs_closure_handoff": {"type": "boolean"},
        "plan_path": {"type": "string"},
        "baseline_sha": {"type": "string"},
        "commit_sha": {"type": "string"},
        "summary": {"type": "string"},
        "blocking_error": {"type": "string"},
    },
    "required": [
        "item",
        "passed",
        "needs_closure_handoff",
        "plan_path",
        "baseline_sha",
        "commit_sha",
        "summary",
        "blocking_error",
    ],
}

CLOSURE_SCHEMA = {
    "type": "object",
    "properties": {
        "item": {"type": "string"},
        "passed": {"type": "boolean"},
        "commit_sha": {"type": "string"},
        "tlr_path": {"type": "string"},
        "blocking_error": {"type": "string"},
    },
    "required": ["item", "passed", "commit_sha", "tlr_path", "blocking_error"],
}

HOTFIX_SCHEMA = {
    "type": "object",
    "properties": {
        "fixed": {"type": "boolean"},
        "modified_paths": {"type": "array", "items": {"type": "string"}},
        "verification": {"type": "string"},
        "blocking_error": {"type": "string"},
    },
    "required": ["fixed", "modified_paths", "verification", "blocking_error"],
}
```
