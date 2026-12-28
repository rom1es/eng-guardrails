# FinOps Audit Prompt Templates

Copy and paste the matching prompt into a **fresh, read-only session** using a fast, low-medium effort model. Each prompt invokes the `finops-audit` skill and stops cleanly after delivering the report.

---

## A. Single Conversation / Bugfix / Housekeeping Audit

```text
Use the `finops-audit` skill to run a FinOps forensic audit of conversation `<CONVERSATION_UUID>` (optional commit: `<COMMIT_SHA>`).

Run:
eng-finops --conv <CONVERSATION_UUID> --git-commit <COMMIT_SHA> --format markdown

Deliver the reproducible report following `audit-report-template.md` (`<= 1,500` words), copying the CLI Markdown tables verbatim. Do not modify files or implement fixes in this session.
```

*(Omit `--git-commit <COMMIT_SHA>` when no commit is associated with the session.)*

---

## B. Multi-Session Work Audit (`Plan + Exec-A + Exec-B`)

```text
Use the `finops-audit` skill to audit `<WORK_ID>` across all its sessions (`Plan`, `Exec-A`, `Exec-B`).

Run:
eng-finops --plan <PATH_TO_PLAN_MD> --conv <EXEC_A_UUID> --conv <EXEC_B_UUID> --stories-count 1 --git-range <BASE_SHA>..<HEAD_SHA> --format markdown

Deliver the reproducible report following `audit-report-template.md`, copying the CLI Markdown tables verbatim and highlighting cliff excess, retries, and attribution gaps. Stop after the report.
```

---

## C. Project / Epic Audit (`--current-worktree` Default)

```text
Use the `finops-audit` skill to run a FinOps audit of the current worktree/epic (`<STORIES_COUNT>` items) against configured `.guardrails.toml` baselines.

On Turn 1, read `audit-report-template.md` in parallel with running:
eng-finops --current-worktree --stories-count <STORIES_COUNT> --format markdown

If `--current-worktree` finds no match, run `--list-projects --format markdown`. Deliver the reproducible report following `audit-report-template.md` (`<= 2,500` words) with ranked `P0`/`P1`/`P2` optimization axes and fresh-session handoff prompts. Do not modify files in this session.
```
