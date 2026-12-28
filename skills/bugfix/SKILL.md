---
name: bugfix
description: Investigate and fix bugs under FinOps discipline using eng-guardrails CLI tools.
---

# Surgical Bugfix Protocol

## Mode A — Diagnosis & Implementation (Default)

### Phase 1 — Bounded Root-Cause Diagnosis (`< 60k` tokens, `<= 12` turns)
1. **Search before reading:** Use `eng-search --pattern "<regex>" --path <dir>` (avoid raw `grep`/`rg` and full-file reads).
2. **Delegate heavy exploration:** If root cause spans `> 3` files or crosses backend + frontend layers, delegate one read-only research pass to return exact paths, line ranges, and root cause.
3. **Scope gate:**
   - **Small fix (`<= 4` files AND `<= 200` inserted LOC, no auth/isolation/schema changes):** Proceed directly to Phase 2.
   - **Broad or sensitive fix:** Write a compact plan to `.agent_check/tmp/bugfix-plan.md` and hand off to a fresh session.

### Phase 2 — Surgical Implementation & Verification (`<= 25` turns)
1. Read only bounded line slices and batch edits per file. Keep modified production files within project size limits.
2. Add targeted regression tests covering the bug and key edge cases in the canonical test layer.
3. Run verification sequentially (avoid `&&` chains):
   - Format modified files (`eng-check fmt-fix <files>` if applicable).
   - Run one targeted test command.
   - Run `eng-check gate --profile post-worker --files <modified_files>`.
4. Commit cleanly only after gates pass (do not push without authorization).

## Mode B — Fresh-Session Closure (Broad/Sensitive Fixes)
1. Run `eng-check stage-diff --base HEAD`.
2. Run diff-anchored edge-case and verification-gap review lenses.
3. Apply valid High/Medium fixes, reformat, and run `eng-check gate --profile pre-merge --files <modified_files>`.
