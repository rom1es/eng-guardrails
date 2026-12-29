---
name: bugfix
description: Investigate and fix bugs under FinOps discipline using eng-guardrails CLI tools.
---

# Surgical Bugfix Protocol

## Hard FinOps & Hygiene Invariants (All Modes)

- **Search from Turn 1:** Use `eng-search --pattern "<regex>" --path <dir>` (exact flag is `--pattern`, NEVER `--query`). **FORBID** raw `rg`/`grep` shell commands and piping test or lint output through `grep`.
- **Zero Read & Write Waste (`R-READ-01` / `R-EDIT-01`):** For `<= 400`-line modules, issue **parallel full-file `read_file` calls** in a single turn instead of fragmented or overlapping slice re-reads (`duplicate_read_rate < 5%`). Use non-overlapping slices (`StartLine = prev_EndLine + 1`) only for files `> 400` lines, and never run confirmatory post-edit `read_file` calls. **NEVER** overwrite a `> 100`-line file with `write_file` on test failure — patch with `edit_file`.
- **No Shell `&&` Chains (`R-CORE-12`):** **FORBID** chaining commands with `&&`, including `git add` and `git commit`. Run every shell command (format, test, gate, `git status`, `git add`, `git commit`) as a separate tool call.

## Mode A — Diagnosis & Implementation (Default)

### Phase 1 — Bounded Root-Cause Diagnosis & Planning (`Q-08` / `R-CORE-13`: `<= 12` planning turns, `<= 60k` planning tokens)
1. **Search before reading:** Run `eng-search` from Turn 1 to locate symbols, call sites, and tests before opening files. Then batch parallel full-file reads for the relevant `<= 400`-line modules.
2. **Delegate heavy exploration:** If root cause spans `> 3` files or crosses backend + frontend layers, spawn **one** read-only `research` (`flash`) subagent to return exact file paths, line ranges, and root cause.
3. **Scope gate & compact hand-off:**
   - **Small fix (`<= 4` files AND `<= 200` inserted LOC, no auth/isolation/guard/schema changes):** Proceed directly to Phase 2 in this session with a single `exit_plan_mode` payload strictly **`< 1,500` output tokens** (`<= 25` execution turns).
   - **Broad, large, or sensitive fix (`> 4` files OR `> 200` inserted LOC OR touching auth, workspace isolation, lifecycle guards, prompts, or DB):** Write a compact `< 1,000`-token plan to `.agent_check/tmp/bugfix-plan.md` (target line ranges + test delta) and **STOP** so implementation runs in a fresh session.

### Phase 2 — Surgical Implementation & Verification (`<= 25` turns)
1. **Targeted edits:** Patch with `edit_file` only; keep every modified production file `<= 400` lines.
2. **Regression tests:** Cover the bug and key edge cases (workspace/scope isolation, error handling, empty/disabled states) in the canonical test layer.
3. **Strictly sequential verification (separate commands, NO parallel background fan-out, NO `&&` chains):**
   - Run `eng-check fmt-fix <modified_py_files>` (if Python files touched).
   - Run **one** targeted unit test command synchronously with `WaitMsBeforeAsync: 10000` (e.g. `.venv/bin/pytest -q <exact_tests>` or `pnpm --filter <pkg> test <exact_test>`) to prevent unnecessary background-task KV-cache wakeups. Do not pipe output through `grep`.
   - Run `eng-check gate --profile post-worker --files <modified_files>` (if backgrounded, end the turn cleanly with no filler message).
4. **No avoidable `enter_plan_mode` hand-back:** **FORBID** calling `enter_plan_mode` when `eng-check gate --profile post-worker` reports only pre-existing out-of-scope `lint_tests` warnings. Verify zero hits in touched files and proceed directly to commit.
5. **Stop cleanly (separate git commands, no `&&`, no `git push`):**
   - **Small low-risk fix:** Run `git status --porcelain`, then `git add <files>`, then `git commit -m "..."` as separate commands (never `git push`).
   - **Broad/large/sensitive fix:** **STOP** after `gate --profile post-worker` passes (ignoring pre-existing out-of-scope `lint_tests` warnings once zero hits in touched files are confirmed). Hand off to a fresh **Mode B (Exec-B)** session.

## Mode B — Fresh-Session Closure (Broad/Sensitive Fixes)
1. Run `eng-check stage-diff --base HEAD`.
2. Run `edge-case-hunter` and `verification-gap` (`flash`) in parallel anchored strictly on the staged diff + `diff-*-signatures.md`.
3. Fix valid High/Medium findings (`edit_file` only), run `eng-check fmt-fix` on touched Python files, and run `eng-check gate --profile pre-merge --files <modified_files>` as separate commands (no `&&`).
4. Do not call `enter_plan_mode` for pre-existing out-of-scope `lint_tests` warnings (verify zero hits in touched files). Once `pre-merge` passes on touched files, run `git status --porcelain`, `git add <files>`, and `git commit -m "..."` as separate commands (no `&&`, no `git push`).
