---
name: run-epic
description: >-
  Orchestrate multi-story epics via a parameterized workflow script using
  repository ticket frontmatter dependencies and deterministic `eng-check` gates.
---

# Run-Epic Orchestrator

Orchestrate multi-item epics using the repository's configured workflow template as single source of truth. Derive paths, branch names, and `after: [...]` dependencies dynamically from ticket frontmatter rather than hardcoding them.

## Step 1 — Turn-1 Batched Discovery

Read the epic specification and ticket files under the configured tickets directory in a single turn. Build the topological execution order from `after: [...]` frontmatter dependencies.

## Step 2 — Execution & Verification Invariants

1. **Pre-closure rotation:** Run `eng-check gate --profile post-worker --auto-format`, `eng-check stage-diff --base <sha>`, and one fast diff-anchored review pass before closure. Rotate to a fresh closure worker whenever context exceeds configured limits (e.g., `100k-120k` tokens or `40-45` turns).
2. **Scoped telemetry attribution:** Record only item-scoped session IDs in plan frontmatter and `eng-check close-story --conv <uuids>` — never mix the shared orchestrator ID into per-item closure commands.
3. **Tool hygiene:** Avoid shell `&&` chains and raw `grep`/`rg`; prefer `eng-search --pattern "<regex>" --path <dir>`. Never push remotely unless explicitly authorized.
4. **Fail-fast hotfix isolation:** Delegate failing gates or review fixes to a fresh stateless fixer worker instead of running fix loops in the orchestrator thread.
5. **Post-epic audit handoff:** Print the exact fresh-session FinOps audit command after completion:

```bash
eng-finops --conv <orchestrator_uuid> --stories-count <N> --git-range <base>..<head> --format markdown
```

## Hard Guardrails

- Keep instruction files compact and repo-relative (zero literal host home paths).
- Run independent items only when their `after: [...]` dependencies are satisfied; serialize shared-worktree mutations.
