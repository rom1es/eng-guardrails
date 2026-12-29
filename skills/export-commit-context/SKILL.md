---
name: export-commit-context
description: >-
  Export a Git commit's full diff and exact full content of all touched files
  into two deterministic Markdown artifacts for code review or AI analysis.
---

# Export Commit Context

Generate two deterministic, review-ready Markdown artifacts for any Git commit using the zero-dependency module bundled in `eng-guardrails`.

## Mandatory Delegation Rule

Never manually reconstruct a commit's diff or file contents with `git show`, `git diff`, or file reads. Always run `eng_guardrails.core.export_commit_context` so outputs are exact, binary-safe, and byte-for-byte idempotent.

## Command

Run from the target repository root:

```bash
eng-export-context [commit] [--out-dir <dir>] [--exclude <glob>]... [--dry-run]
```

Or via module invocation:

```bash
python -m eng_guardrails.core.export_commit_context [commit] [--out-dir <dir>] [--exclude <glob>]... [--dry-run]
```

Or via `uvx`:

```bash
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.2.0 eng-export-context [commit] --dry-run
```

### Arguments

- `[commit]`: Commit hash, tag, or ref (default: `HEAD`).
- `--out-dir <dir>`: Output directory (default: `dist/commit-context`).
- `--exclude <glob>`: Repeatable glob pattern to exclude paths (e.g., `--exclude "*.lock" --exclude "pnpm-lock.yaml"`).
- `--dry-run`: Validate the commit and print planned output paths without writing files.

## Required Output to Return

After exit code `0`, report:
1. Resolved commit short hash and full hash.
2. Counts of included and excluded files.
3. Exact generated artifact paths:
   - `<out-dir>/<short_hash>_diff.md`
   - `<out-dir>/<short_hash>_files.md`
