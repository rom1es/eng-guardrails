---
name: finops-audit
description: >-
  Run reproducible, low-token FinOps forensic audits of agent conversations,
  stories, epics, or projects using `eng-finops` against configured `.guardrails.toml`
  baselines. Use when auditing token consumption, WtU cost, KV-cache cliffs,
  or optimization axes for a conversation UUID, plan file, or project.
---

# FinOps Audit Protocol

Audit conversations, stories, epics, or projects deterministically in a **3-turn flow** (`2-3` turns typical; `<= 4` turns hard cap) by delegating transcript parsing, configured FinOps compliance checks, KV-cache cliff attribution, and report gap math to `eng-finops`.

## Self-FinOps Budget

- **Recommended model profile:** `fast` (Low-Medium effort) targeting `35k-75k` WtU for routine single-conversation audits.
- **Turns:** `3-turn` flow (Turn 1 batch-read `audit-report-template.md` in parallel with running the single CLI command -> Turn 2 optional bounded drill-down -> Turn 3 deliver report & clean stop).
- **Peak context:** `< 50k` tokens.
- **Mode:** Strictly read-only. Never edit code, run `git commit`/`merge`, or chain implementation into an audit session.

## Workflow

### Step 1 — Turn-1 Batch: Template Read + One Deterministic Forensic Command

On **Turn 1**, read [audit-report-template.md](./references/audit-report-template.md) in parallel with running one CLI command:

```bash
# Current worktree / epic audit (auto-excludes active conv)
eng-finops --current-worktree --stories-count <N> --format markdown

# List available projects when --current-worktree reports no match
eng-finops --list-projects --format markdown

# Single conversation (or repeated --conv)
eng-finops --conv <uuid> --format markdown

# Single conversation paired with its commit or range (adds WtU / 1k LOC)
eng-finops --conv <uuid> --git-commit <sha> --format markdown

# Plan frontmatter + execution UUID(s)
eng-finops --plan <path-to-plan.md> --conv <exec_uuid> --stories-count 1 --format markdown

# Fallback project name/UUID lookup
eng-finops --project-name <name> --stories-count <N> --format markdown
eng-finops --project-id <project_uuid> --stories-count <N> --format markdown
```

Use `--format json --output .agent_check/tmp/finops-audit.json` only when saving machine-readable output. Do **not** read the full JSON dump back into context when Markdown output suffices.

### Step 2 — Bounded Drill-Down (Optional, Max 1-2 Commands)

Run **only** when Step 1 leaves an unexplained cold-miss cliff, a `FAIL`/`P0` anomaly, or an unclear error sample requiring exact step context. Skip Step 2 entirely when the forensic bundle already explains every cliff and cost driver.

### Step 3 — Deliver Reproducible Report & Clean Stop

1. Format the final answer strictly using [audit-report-template.md](./references/audit-report-template.md) and copy CLI Markdown tables verbatim.
2. Keep output under `1,500` words (single conversation) or `2,500` words (project/epic).
3. End with copy-pasteable fresh-session remediation prompt(s) for actionable `P0`/`P1` items, then stop cleanly.

For standardized user requests, reuse [audit-prompt-templates.md](./references/audit-prompt-templates.md).

## Hard Guardrails

- Do not run `eng-finops --help`, ad-hoc SQLite queries, or source reads just to look up flags or thresholds; `.guardrails.toml` and `eng-finops` encode them canonically.
- Never invoke raw `grep` or `rg` shell commands; use `eng-search --pattern "<regex>" --path <dir>` if searching is needed.
- Never implement fixes, open branches, or commit inside the audit thread.
