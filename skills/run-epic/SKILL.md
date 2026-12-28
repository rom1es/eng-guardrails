---
name: run-epic
description: >-
  Orchestrate multi-item epics via run_workflow using the configured workflow
  template, ticket frontmatter dependencies, and deterministic eng-check gates.
---

# Run-Epic Orchestrator

Orchestrate multi-item epics through `run_workflow` using `_bmad/custom/playbooks/epic-run-workflow-template.md` (or [references/epic-run-workflow-template.md](./references/epic-run-workflow-template.md)) as the single source of truth. Never duplicate its Python script inline and never edit upstream `.agents/skills/bmad-*` or `bmod-*` files (`INV-4`).

## Step 1 — Turn-1 Batched Discovery

In a single turn, read the workflow template, the target `epic-*.md`, and its ticket files under `tickets/`.
- Extract the topological execution order and `after: [...]` dependency graph dynamically from ticket frontmatter.
- Derive epic paths, ticket paths, domain, active branch, and base SHA at runtime — never hardcode item IDs, paths, or branch names.

## Step 2 — Generate & Run `run_workflow` Script

Write the parameterized workflow script to the conversation scratch directory from the template, then launch it with `run_workflow(ScriptPath=...)`. Preserve all five invariants:

1. **Pre-closure rotation (`Q-08`):** Run `eng-check gate --profile post-worker --auto-format --story-id <id>`, `eng-check stage-diff --base <sha>`, and one `quick` flash review (`<= 15-20` turns anchored on `.agent_check/tmp/diff-*.diff`; zero `&&` chains; verify paths and line bounds before `read_file`). Whenever context exceeds `100k-120k` tokens or `40-45` turns, hand off `close-story` and Step 9 (`9a`-`9d` separate git commands) to a fresh closure worker receiving only `{plan_file}` and `.agent_check/gate_verdict.json`.
   - Pre-close hygiene before closure (NEVER run `close-story --help`): verify `baseline_revision`, item-scoped `plan_conv_id`/`exec_conv_ids`, `post-worker` PASS in `.agent_check/gate_verdict.json`, and `stage-diff` + `quick` review complete; omit `NotificationTimeoutSeconds` or set `>= 600`; hard cap `<= 2` `close-story` attempts.
   - Exact closure command: `eng-check close-story --plan <path> --story <id> --domain <domain> --base-rev <baseline_sha> --conv <item_scoped_uuids>`
2. **Item-scoped plan & TLR attribution:** Record only item-scoped worker/planner/closure UUIDs in `plan_conv_id`, `exec_conv_ids`, and `close-story --conv` — **never** pass the shared epic orchestrator UUID into per-item `close-story` invocations (attributed once at epic level via `eng-finops --conv <orchestrator_uuid>`).
3. **Tool hygiene:** Zero `&&` shell chains, zero raw `grep`/`rg` (use `eng-search --pattern "<regex>" --path <dir>`), and never run `git push`.
4. **Fail-fast hotfix isolation (`Q-08` / `Q-08b`):** Delegate any item or Phase 2 fail-fast fix to a fresh `quick` (`model="flash"`) worker via `run_quick_hotfix(...)` — never edit code or run fix loops inside the orchestrator thread.
5. **In-workflow epic-done bookkeeping & post-epic audit handoff:** Run final epic-done bookkeeping (marking `epic-*.md` `done` and committing cleanly) **inside the `run_workflow` script itself** so the orchestrator stays thin (`<= 60k` context). During post-`run_workflow` wrap-up, **NEVER call `enter_plan_mode`** — print the exact fresh-session FinOps audit command and stop:

```bash
eng-finops --conv <orchestrator_uuid> --stories-count <N> --git-range <base>..<head> --format markdown
```

## Hard Guardrails

- Keep instruction files compact and repo-relative (zero literal host home paths).
- Run independent items only when their `after: [...]` dependencies are satisfied; serialize shared-worktree (`workspace="inherit"`) mutations.
