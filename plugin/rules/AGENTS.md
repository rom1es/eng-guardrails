# Engineering Guardrails Rules

- Prefer deterministic CLI checks (`eng-check`, `eng-search`, `eng-scout`, `eng-finops`, `eng-lint-tests`) over ad-hoc shell exploration.
- Configure stack paths, exclusions, coverage floors, and FinOps baselines in `.guardrails.toml`.
- Search with `eng-search --pattern "<regex>" --path <dir>` instead of raw `grep`/`rg`, and read files by bounded symbol slices.
- Batch edits per file and skip confirmatory post-edit full-file re-reads.
- Run commands individually (avoid shell `&&` chains) and run verification gates strictly sequentially.
- Keep diffs clean and anchored: verify changed lines via `eng-check stage-diff --base <sha>` before review or closure.
- Target-repository Python tools always run via the host environment's `ToolchainEnv.python_bin`, never the tool's own interpreter.
