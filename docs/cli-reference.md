# CLI Reference

Every flag, default, and subcommand below is extracted directly from `pyproject.toml` and the parser definitions in `src/eng_guardrails/`.

## Console Entrypoints

| Command | Module Entrypoint | Purpose |
| --- | --- | --- |
| `eng-check` | `eng_guardrails.core.agent_check:main` | Staged check runner, deterministic gate profiles, and lifecycle subcommands |
| `eng-search` | `eng_guardrails.core.agent_search:main` | Bounded regex/literal repository search with noise exclusions |
| `eng-scout` | `eng_guardrails.core.scout_pack:main` | Zero-token Phase 0 AST/GitNexus scout pack generator |
| `eng-finops` | `eng_guardrails.core.agent_finops_audit:main` | Single-command FinOps forensic audit bundle |
| `eng-lint-tests` | `eng_guardrails.stacks.python.lint_tests:main` | Anti-bloat, anti-padding, quarantine, and security test linter |
| `eng-tlr` | `eng_guardrails.core.generate_story_tlr:main` | Deterministic zero-token Tech Lead Report generator |
| `eng-mutmut` | `eng_guardrails.stacks.python.mutmut_gate:main` | Fail-closed ephemeral `mutmut` gate and sequential batch runner |
| `eng-export-context` | `eng_guardrails.core.export_commit_context:main` | Deterministic Markdown export of a Git commit's diff and full touched files |
| `eng-sync` | `eng_guardrails.core.ide_sync:main` | Local IDE skills and BMAD v7.3.0 override materializer |
| `eng-skills` | `eng_guardrails.core.skills_sync:main` | Sync bundled agent skills into `.agents/skills/` (copy, symlink, or check) |

---

## `eng-check`

### Stages

```text
eng-check <stage> [options]
```

Supported `<stage>` values: `static`, `impact`, `full`, `all`, `fuzz`, `budget`, `gate`, `e2e-shards`, `preflight`.

| Flag | Default | Applies To | Description |
| --- | --- | --- | --- |
| `--files <path...>` | `None` | `static`, `impact`, `all`, `gate` | Explicit touched file paths. |
| `--no-skip` | `False` | `static`, `impact`, `full`, `all`, `budget`, `gate` | Ignore cached receipts and fast-verdict reuse; force execution. |
| `--maxfail <N>` | `None` | `impact` | Abort Stage 2 after `N` failures (rejected on `full`). |
| `--explain` | `False` | `impact`, `all` | Print why each test target was selected. |
| `--budget` | `False` | `static`, `impact`, `full`, `all`, `fuzz` | Run `budget` after the requested stage succeeds. |
| `--max-unit-test-s <float>` | `None` | `budget`, `--budget` | Override per-unit-test duration cap (`CLI > env > config`). |
| `--profile <name>` | `"post-worker"` | `gate` | One of `post-worker`, `post-fixer`, `pre-merge`. |
| `--worker-finish <path>` | `None` | `gate` | Worker finish JSON for narrative-claim contradiction telemetry. |
| `--verdict-out <path>` | `.agent_check/gate_verdict.json` | `gate`, `e2e-shards` | Output path for verdict JSON (defaults to `.agent_check/e2e_shards_verdict.json` for `e2e-shards`). |
| `--coverage-xml <path>` | `None` | `gate` (`pre-merge`) | Cobertura XML path (auto-detects `.agent_check/coverage.xml`). |
| `--base-rev <rev>` | `None` | `full`, `all`, `gate` | Base Git revision for diff-cover, Tier-1 coverage, and branch touched files. |
| `--skip-docs-site` | `False` | `full`, `all`, `gate` | Skip `check_implementation_docs.py` and `site:check`. |
| `--skip-coverage` | `False` | `gate` (`pre-merge`) | Skip `coverage-gate` and `diff-cover` and write digest-verified `pre_merge_fast_verdict.json`. |
| `--reuse-fast-verdict` | `False` | `gate` (`pre-merge`) | Reuse verified `pre_merge_fast_verdict.json` for non-coverage checks (ignored with `--no-skip`). |
| `--auto-format` | `False` | `gate` | Run `ruff check --fix` and `ruff format` on touched Python files before checking. |
| `--timeout-s <int>` | `120` | `gate` | Per-check timeout in seconds. |
| `--story-id <id>` | `None` | `gate` | Enable `fixer-guard` enforcement on `post-worker` and `post-fixer` profiles. |
| `--spec-scope <scope...>` | `None` | `e2e-shards` | Playwright `.spec.ts` files, directories, or globs to run. |
| `--shards <int>` | `4` | `e2e-shards` | Number of deterministic Playwright shards. |
| `--concurrency <int>` | `1` | `e2e-shards` | Max concurrent Playwright shard processes. |
| `--shard-timeout-s <int>` | `600` | `e2e-shards` | Per-shard timeout in seconds. |
| `--story <path>` | *(required)* | `preflight` | Story or plan Markdown file path. |
| `--impact-json <path>` | `None` | `preflight` | Optional impact JSON file merged into scope estimation. |
| `--impact-files <path...>` | `None` | `preflight` | Extra impacted file paths merged into scope estimation. |
| `--max-files <int>` | config | `preflight` | Override `max_story_files` ceiling. |
| `--allow-oversize` | `False` | `preflight` | Permit exceeding `max_story_files` or token warning cap when `--reason` is set. |
| `--reason <text>` | `""` | `preflight` | Rationale required with `--allow-oversize`. |
| `--root <path>` | repo root | `preflight` | Target repository root. |

Common invocations:

```bash
eng-check static --files src/app/service.py
eng-check impact --files src/app/service.py --explain --maxfail 3
eng-check full --base-rev origin/main
eng-check gate --profile post-worker --auto-format --story-id story-1.2
eng-check gate --profile pre-merge --base-rev origin/main --skip-coverage
eng-check gate --profile pre-merge --base-rev origin/main --reuse-fast-verdict
eng-check e2e-shards --shards 4 --concurrency 2 --spec-scope apps/web/e2e/auth
eng-check preflight --story _bmad-output/tickets/story-1.2-plan.md
```

### Dispatched Subcommands

`eng-check` also dispatches nine subcommands (auto-injecting `--root <repo_root>` where supported):

| Subcommand | Exact Flags & Behavior |
| --- | --- |
| `eng-check run` | `[--timeout-s 300.0] [--kill-grace-s 10.0] [--label run] -- <cmd...>` — Execute any command with bounded output, noise filtering, SIGTERM/SIGKILL grace, and raw log offloading. |
| `eng-check search` | Forwards to `eng-search` with `--root <repo_root>` if omitted. |
| `eng-check stage-diff` | `--base` / `--base-rev <sha>` *(required)*, `[--out <path>]`, `[--root <dir>]`, `[--config <toml>]`, `[--include-planning-artifacts]` — Write filtered unified diff and companion `*-signatures.md` under `.agent_check/tmp/`. |
| `eng-check fixer-guard` | `--story <id>` *(required)*, `[--root <dir>]`, `[--reason <text>]`, and one mutually exclusive mode: `--check`, `--record-dispatch`, `--record-outcome` (with exactly one of `--success` or `--failure`), or `--reset` (requires `--operator-ack`). |
| `eng-check close-story` | `--plan <path>` *(required)*, `[--story <id>]`, `[--domain "General (feature)"]`, `[--conv <uuid>]...`, `[--transcripts-dir <dir>]`, `[--mutmut-results <json>]`, `[--base-rev <sha>]`, `[--date YYYY-MM-DD]`, `[--no-skip]`, `[--root <dir>]` — Fail-closed deterministic closure runner. |
| `eng-check phase0` | `--story <path>` *(required)*, `[--root <dir>]`, `[--max-files <int>]`, `[--allow-oversize]`, `[--reason <text>]`, `[--out <path>]`, `[--config <toml>]` — Synchronous preflight + GitNexus/AST blast radius + scout pack + ticket lookup. |
| `eng-check fmt-check` | `<files...>`, `[--root <dir>]`, `[--max-lines 400]`, `[--no-format]`, `[--json]` — Runs `ruff format` (unless `--no-format`), `ruff check`, `mypy --strict`, and production line-count check (`tests/**` warn-only, `docs/` and `infra/migrations/` exempt). |
| `eng-check fmt-fix` | `<files...>`, `[--root <dir>]`, `[--max-lines 400]`, `[--json]` — Runs `ruff check --fix`, `ruff format`, and line-count check. |
| `eng-check sync-ide` | Forwards to `eng-sync` with `--root <repo_root>` if omitted. |
| `eng-check sync-skills` | `[<target>] [--target/--root <dir>] [--copy \| --symlink \| --check] [--skills <name1,name2>]` — Forwards to `eng-skills`. |

---

## `eng-search`

Bounded repository search that automatically excludes built-in noise paths (`node_modules/`, `.venv/`, `.git/`, `.agent_check/`, `.gitnexus/`, `mutants/`, `dist/`, `generated/`, lockfiles, caches, reports) plus `.rgignore` entries.

| Flag / Arg | Default | Description |
| --- | --- | --- |
| `<pattern>` or `--pattern` / `--regex` | *(required)* | Regex (or literal with `--fixed-strings`). Do not pass conflicting positional and flag patterns. |
| `--root <path>` | `cwd` | Repository root. |
| `--path <subpath...>` | `None` | Optional relative subpath(s) to restrict search. |
| `--max-lines <int>` | `40` | Maximum hits returned (hard cap `80`). |
| `--max-cols <int>` | `200` | Maximum columns per line before truncation. |
| `--fixed-strings` | `False` | Treat pattern as a literal string. |

```bash
eng-search --pattern "def build_gate_plan" --path src
eng-search "TODO(" --fixed-strings --max-lines 20
```

> **Note:** `eng-search` does not accept `--glob` or `--query`.

---

## `eng-scout`

Generates a deterministic zero-token Phase 0 Markdown scout pack containing target symbol slices and line ranges, 1-hop GitNexus/AST blast radius, existing test estate inventory, and matching capability/fixture rows.

| Flag | Default | Description |
| --- | --- | --- |
| `--story <path>` | `None` | Story/plan Markdown file from which targets and query tokens are extracted. |
| `--targets <file...>` | `None` | Explicit repo-relative target files. |
| `--query <keyword>` | `[]` | Repeatable domain or capability keywords. |
| `--out <path>` | `.agent_check/scout_pack.md` or `.agent_check/tmp/scout_pack-<story_id>.md` | Output path (`-` writes to stdout). |
| `--max-tests <int>` | `8` | Max test files listed per layer. |
| `--max-files <int>` | config | Override `max_story_files` ceiling. |
| `--config <path>` | `None` | Explicit `.guardrails.toml` path. |

```bash
eng-scout --story _bmad-output/tickets/story-1.2-plan.md
eng-scout --targets src/auth/service.py --query auth permissions --out -
```

---

## `eng-finops`

Produces a reproducible FinOps forensic audit bundle covering weighted token units (WtU), model-tier shares, KV-cache cliff attribution, read-discipline KPIs, compliance checks, and optional TLR attribution.

| Flag | Default | Description |
| --- | --- | --- |
| `--conv <uuid>` | `[]` | Repeatable root conversation UUID (supports comma-separated values). |
| `--plan <path>` | `None` | Plan Markdown file providing `plan_conv_id` / `exec_conv_ids`. |
| `--project-id <uuid>` | `None` | Audit all conversations matching a project ID. |
| `--project-name <name>` | `None` | Match project by ID or workspace URI substring. |
| `--current-worktree` | `False` | Resolve project by current Git worktree (auto-excludes active env conv). |
| `--list-projects` | `False` | List projects from `conversation_summaries.db` (cannot combine with target flags). |
| `--story <id>` | `None` | Optional story filter for attribution. |
| `--transcripts-dir <path>` | env / default | Override transcripts directory. |
| `--summaries-db <path>` | auto | Explicit path to `conversation_summaries.db`. |
| `--tlr-dir <path>` | `docs/implementation-artifacts/tech-lead-reports` | Directory scanned for TLR cost attribution. |
| `--no-tlr` | `False` | Disable TLR attribution lookup. |
| `--git-commit <sha>` | `None` | Compute `wtu_per_1k_loc` from a commit or `A..B` range. |
| `--git-range <range>` | `None` | Compute `wtu_per_1k_loc` from a Git range. |
| `--stories-count <int>` | `None` | Divide total WtU by story count for per-story compliance checks. |
| `--max-project-convs <int>` | `40` | Safety cap for project-wide audits. |
| `--allow-large-project` | `False` | Allow auditing more than `--max-project-convs` conversations. |
| `--no-subagents` | `False` | Exclude child subagent transcripts. |
| `--no-workflow-children` | `False` | Exclude `run_workflow` child transcripts. |
| `--cost-config <path>` | `None` | Optional JSON cost-model overrides. |
| `--format` | `"markdown"` | Output format: `markdown` or `json`. |
| `--output <path>` | stdout | Write rendered report to file. |
| `--strict` | `False` | Exit `1` if `0` conversations matched. |

```bash
eng-finops --current-worktree --stories-count 5 --format markdown
eng-finops --conv <uuid> --git-commit HEAD --format markdown
eng-finops --plan path/to/story-plan.md --format json --output .agent_check/tmp/finops.json
```

---

## `eng-lint-tests`

Runs anti-bloat, anti-padding, quarantine, and security checks across Python and Playwright test suites.

| Flag | Default | Description |
| --- | --- | --- |
| `--strict` | `True` (default) | Zero fake-SQL and zero legacy redundancy exemptions. |
| `--ratchet` | `False` | Legacy mode honoring JSON `fake_sql_engine_files` and `redundancy_audit_exempt_files` allowlists. |
| `--generate-baseline` | `False` | Scan the repository and write/refresh the ratchet JSON file. |
| `--ratchet-file <path>` | `scripts/lint_tests_ratchet.json` | Path to ratchet JSON allowlist. |
| `--quarantine-file <path>` | `scripts/test_quarantine.json` | Path to quarantine registry JSON. |

```bash
eng-lint-tests
eng-lint-tests --ratchet --ratchet-file scripts/lint_tests_ratchet.json
eng-lint-tests --generate-baseline
```

---

## `eng-tlr`

Deterministically renders a zero-token Tech Lead Report from plan frontmatter, gate verdict JSON, git lineage, optional scout pack, `mutmut` results, triage fallback, token telemetry, and rule byte counts.

| Flag | Default | Description |
| --- | --- | --- |
| `--plan <path>` | *(one of `--plan` or `--ticket-dir`)* | Path to `<leaf-stem>-plan.md`. |
| `--ticket-dir <path>` | *(mutually exclusive w/ `--plan`)* | Epic or backlog ticket directory (requires `--ref`). |
| `--ref <ref>` | `None` | Ticket ref/id when using `--ticket-dir`. |
| `--story <id>` | `None` | Optional story ID for artifact resolution and header. |
| `--scout-pack <path>` | auto | Explicit scout pack Markdown path. |
| `--mutmut-results <path>` | `None` | Single or batch `mutmut` results JSON. |
| `--triage-json <path>` | `None` | Fallback review triage JSON when the plan lacks `## Review Triage Log`. |
| `--gate-verdict <path>` | `.agent_check/gate_verdict.json` | Gate verdict JSON path. |
| `--token-report-json <path>` | `.agent_check/token_report.json` | Token telemetry JSON path (auto-collects if missing and transcripts exist). |
| `--rules-bytes-json <path>` | `.agent_check/rules_bytes.json` | Rules byte budget JSON (auto-computes from `AGENTS.md` if missing). |
| `--base-rev <rev>` | plan `baseline_revision` | Override base Git revision. |
| `--head-rev <rev>` | `"HEAD"` | End Git revision. |
| `--date <YYYY-MM-DD>` | today (UTC) | Report date. |
| `--domain <label>` | `"General (feature)"` | Domain label for catalog/index. |
| `--out <path>` | `<tlr_dir>/<derived>.md` | Explicit output Markdown path. |
| `--repo-root <path>` | repo root | Repository root. |
| `--sync-index` | `False` | Run `scripts/generate_tlr_index.py` if present. |
| `--allow-partial` | `False` | Allow missing verdict or `baseline_revision`. |
| `--check` | `False` | Exit `1` if the output file is missing or drifted. |

---

## `eng-mutmut`

Fail-closed mutation testing gate supporting single-package runs and sequential `--batch` manifests.

| Flag / Arg | Default | Description |
| --- | --- | --- |
| `--package <dir>` | *(mutually exclusive w/ `--batch`)* | Package directory containing `pyproject.toml` and `src/`. |
| `--batch <manifest.json>` | *(mutually exclusive w/ `--package`)* | Sequential batch manifest JSON. |
| `--story-id <id>` | manifest / `"batch"` | Story ID for batch output naming. |
| `--results-out <path>` | `.agent_check/tmp/mutmut-results-<story_id>.json` | Override batch results JSON output path. |
| `--only-mutate <path>` | `None` | Repeatable module path starting with `src/` or `<package>/src/`. |
| `--test-path <path>` | `None` | Repeatable repo-relative test file/directory selector. |
| `--write-survivors <path>` | `None` | Write surviving mutant baseline JSON on pass. |
| `--baseline-survivors <path>` | `None` | Fail if any new surviving mutants appear relative to baseline. |
| `--triage-report <path>` | `None` | Write Tier-1 survivor triage JSON report. |
| `--min-score <float>` | `None` | Minimum mutation score (`killed / (killed + survived)` %). |
| `--max-children <int>` | `None` | Max `mutmut` worker child processes. |
| `--keep-mutants` | `False` | Retain ephemeral workspace or `mutants/` directory after execution. |
| `[targets...]` | `[]` | Optional mutant selectors forwarded to `mutmut run`. |

```bash
eng-mutmut --package apps/api --only-mutate src/my_app/auth.py --test-path tests/unit/test_auth.py --min-score 75
eng-mutmut --batch .agent_check/tmp/mutmut-batch.json --story-id story-1.2
```

---

## `eng-export-context`

Exports a Git commit's full diff and full contents of all touched files into two deterministic, binary-safe Markdown artifacts (`<short_hash>_diff.md` and `<short_hash>_files.md`).

| Flag / Arg | Default | Description |
| --- | --- | --- |
| `[commit]` | `"HEAD"` | Commit hash, tag, or Git ref. |
| `--out-dir <dir>` | `dist/commit-context` | Output directory for Markdown artifacts. |
| `--exclude <glob>` | `[]` | Repeatable glob pattern to exclude paths. |
| `--dry-run` | `False` | Validate commit and print output paths without writing files. |
| `--repo <path>` | `cwd` | Target Git repository path. |

---

## `eng-sync`

Materializes bundled skills and rendered BMAD v7.3.0 overrides locally while keeping consumer repositories clean and vendor-agnostic.

| Flag | Default | Description |
| --- | --- | --- |
| `--root <path>` | repo root | Target repository root. |
| `--config <path>` | `None` | Explicit `.guardrails.toml` path. |
| `--ide` | `"antigravity"` | Target skill layout: `antigravity`, `claude`, `cursor`, or `all`. |
| `--bmad` | `False` | Copy `bmod-eng-guardrails` and render `_bmad/custom/*` overrides. |
| `--cli-mode` | `"path"` | Rendered command style: `path` or `uvx`. |
| `--cli-prefix <str>` | `None` | Explicit CLI prefix override. |
| `--allow-tracked` | `False` | Warn instead of failing when target directories are not gitignored. |
| `--check` | `False` | Exit `1` on missing or drifted managed files. |
| `--clean` | `False` | Remove only files recorded in `.agent_check/ide_sync_manifest.json`. |

---

## Additional `python -m` Utility Modules

| Module | Purpose |
| --- | --- |
| `eng_guardrails.core.agent_token_report` | Token, cache-hit, and read-discipline report (`--transcripts-dir`, `--story`, `--plan`, `--conv`, `--project-id`, `--summaries-db`, `--no-subagents`, `--strict`, `--cost-config`, `--format`, `--output`). |
| `eng_guardrails.core.check_agent_rules` | Byte-budget, `@[...]` include-cycle, truncation-marker, and Rule ID uniqueness check (`--root`). |
| `eng_guardrails.core.lint_agent_governance` | Governance drift check for retired v6 tokens, threshold contradictions, and BMAD customizations (`--root`). |
| `eng_guardrails.core.check_markdown_english` | English-only audit for Markdown files (`--path`, `--strict`, `--json`, `--repo-root`). |
| `eng_guardrails.stacks.python.coverage_gate` | Standalone Tier-1 Cobertura XML branch coverage reporter/enforcer (`--xml`, `--mode`, `--enforce-domain`, `--target`, `--absolute-module-floor`, `--touched-only`, `--base-rev`, `--fail-on-missing`). |
| `eng_guardrails.stacks.python.test_redundancy_audit` | Per-test `.coverage` dynamic-context redundancy analyzer and regression gate (`--coverage-db`, `--save-baseline`, `--verify-against`, `--scope-prefix`, `--ignore-module`, `--top`). |
| `eng_guardrails.stacks.python.run_test_audit` | Full test-asset audit orchestrator (`--out-dir`, `--run-id`, `--reuse-coverage`, `--include-fuzz`, `--skip-pytest`, `--skip-vitest`, `--skip-playwright`, `--with-mutmut`). |

---

## Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | Success, or clean `SKIP` (for example, `eng-finops` / `agent_token_report` when no transcripts directory exists). |
| `1` | Gate, test, lint, coverage, drift (`--check`), or strict-mode verification failure. |
| `2` | Fail-fast operator, validation, or CLI guard: `fixer-guard` cap breach (`HALT_OPERATOR_REQUIRED`) or missing `--operator-ack`, `mutmut` validation error (bad scope/manifest/baseline), `scout-pack` story resolution error, `eng-finops` / `agent_token_report` invalid scope or missing `--conv`, or `check_markdown_english` missing `--path`. |
| `124` | Subprocess timeout after `SIGTERM` + grace period + `SIGKILL`. |
| `127` | Missing executable binary or `required_path` on disk. |

---

## `.agent_check/` Artifacts

| Path | Producer | Contents |
| --- | --- | --- |
| `.agent_check/logs/*.log` | `bounded_exec.py` | Full unfiltered stdout/stderr offloaded from bounded runs |
| `.agent_check/receipts/<stage>-<digest>.json` | `receipts.py`, `stage_full_helpers.py` | SHA-256 stage receipts (`static`, `budget`, `full`, `full-unit`, `full-pg18`, `full-vitest`, `full-diff-cover`) |
| `.agent_check/state/last_failure.json` | `receipts.py` | Bounce-rule failure snapshot |
| `.agent_check/state/<story_id>.json` | `fixer_guard.py` | Per-story fixer dispatch and consecutive-failure counters |
| `.agent_check/gate_verdict.json` | `gate_runner.py` | Atomic machine-readable verdict for `post-worker`, `post-fixer`, or `pre-merge` |
| `.agent_check/pre_merge_fast_verdict.json` | `gate_fast_verdict.py` | Digest-verified `pre-merge --skip-coverage` checks for `--reuse-fast-verdict` |
| `.agent_check/e2e_shards_verdict.json` | `playwright_shards.py` | Atomic completeness verdict across Playwright shards |
| `.agent_check/coverage.xml` & `diff_cover.patch` | `coverage_gate.py` | Combined Cobertura XML and unified Python source patch |
| `.agent_check/cov_hook/sitecustomize.py` | `coverage_gate.py` | Auto-start coverage hook injected into xdist worker subprocesses |
| `.agent_check/token_report.json` | `close_story.py` | Telemetry JSON consumed by `eng-tlr` |
| `.agent_check/scout_pack.md` | `eng-scout` | Default scout pack output (without `--story`) |
| `.agent_check/tmp/scout_pack-<story_id>.md` | `phase0`, `eng-scout` | Story-scoped scout pack |
| `.agent_check/tmp/diff-<short_sha>.diff` | `stage-diff` | Filtered unified diff for review lenses |
| `.agent_check/tmp/diff-<short_sha>-signatures.md` | `stage-diff` | Changed symbol signatures plus 1-hop caller/callee interfaces |
| `.agent_check/tmp/mutmut-results-<story_id>.json` | `eng-mutmut --batch` | Consolidated batch mutation results JSON |
| `.agent_check/ide_sync_manifest.json` | `eng-sync` | Ownership manifest of synced IDE skills and BMAD overrides |
