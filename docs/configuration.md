# Configuration Reference

`eng-guardrails` uses `.guardrails.toml` as its repository configuration single source of truth (SSOT). Every default is generic and tool-agnostic with zero hardcoded project paths or domain rules.

## Resolution Order & Layer Merging

`load_guardrails_config()` in `src/eng_guardrails/core/guardrails_config.py` resolves layers from lowest to highest precedence:

1. Built-in generic defaults (`GuardrailsConfig()`)
2. `_bmad/config.toml` *(module table only: `[modules.eng-guardrails]`, `[eng-guardrails]`, or `[guardrails]`)*
3. `_bmad/custom/config.toml` *(module table only)*
4. `_bmad/custom/eng-guardrails.toml` *(module table or top-level keys)*
5. `.guardrails.toml` *(module table or top-level keys)*
6. Explicit `--config <path>` *(replaces automatic layer merging; module table or top-level keys)*

**Deep-merged sections:** When multiple layers define the same table among `workspace`, `env`, `impact`, `lint_tests`, `finops`, `architecture`, `closure`, `review`, or `ide`, keys merge across layers instead of replacing the whole table.

**Key alias:** `unit_test_budget_s` is canonical; `max_unit_test_s` is accepted as a legacy alias and canonicalized per layer so a higher layer overrides a lower layer cleanly.

**Boolean coercion:** `coerce_bool()` accepts TOML booleans or exact `"true"`/`"false"` strings (case-insensitive). `coerce_int()` and `coerce_float()` reject booleans.

---

## `.guardrails.toml` Schema

### Top-Level Keys

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `stack` | `string` | `"generic"` | Repository stack identifier (e.g. `"python-ts"`, `"ts-react"`, `"go"`). |
| `diff_cover_min` | `int` | `80` | Minimum executable diff coverage percentage for `diff-cover`. |
| `tier1_branch_min` | `float` | `80.0` | Minimum branch coverage percentage for Tier-1 risk modules. |
| `max_story_files` | `int` | `15` | Default file ceiling in `preflight` and `eng-scout` before requiring `--allow-oversize`. |
| `unit_test_budget_s` | `float` | `1.0` | Per-unit-test duration cap in seconds (`max_unit_test_s` legacy alias). |
| `max_mocks_per_test` | `int` | `10` | Advisory mock cap passed into rendered BMAD overrides. |
| `max_agents_bytes` | `int` | `4096` | Maximum allowed byte size for root `AGENTS.md` in `check_agent_rules`. |
| `max_always_on_bytes` | `int` | `20480` | Maximum combined byte budget for all always-on rule files (below the 24,000 B truncation limit). |
| `diff_excludes` | `list[str]` | `[]` | Globs or directory prefixes excluded from `stage-diff`, `preflight`, and `eng-scout`. |
| `planning_artifact_excludes` | `list[str]` | `[]` | Extra excludes applied by `stage-diff` unless `--include-planning-artifacts` is passed. |
| `implementation_artifacts_prefix` | `string` | `""` | Path prefix excluded from `compute_code_digest` so doc/report edits keep `full` and `budget` receipts warm. |
| `tier1_enforced_domains` | `list[str]` | `[]` | Domain keys from `[tier1_domain_specs]` enforced during combined coverage runs. |
| `tier1_wave1_hardened_modules` | `list[str]` | `[]` | Optional hardened Tier-1 module identifiers. |
| `barrel_hub_modules` | `list[str]` | `[]` | Dotted Python modules excluded from reverse-import BFS expansion to prevent full-repo test explosions. |

### `[workspace]`

All `[workspace]` keys are also accepted at the top level for backward compatibility.

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `python_pkg_roots` | `list[str]` | `[]` | Python package directories passed to `mypy --strict`. |
| `python_src_roots` | `list[str]` | `[]` | Python `src/` roots added to `PYTHONPATH` in ephemeral `mutmut` runs (auto-discovers `packages/*/src` and `apps/*/src` when empty). |
| `ts_packages` | `table` or `list` | `[]` | Mapping `{ "apps/web" = "@my/web" }` or list of `["path", "pkg_name"]` / `{ path, name }` pairs for Vitest/typecheck routing. |
| `ts_web_package` | `string` | `""` | Primary web app package name added transitively during `post-worker` / `post-fixer` TS typechecks and Playwright runs. |
| `ts_web_root` | `string` | `""` | Repo-relative path to the primary web app directory. |
| `ts_ui_roots` | `list[str]` | `[]` | Path prefixes triggering `*-audit.test.ts(x)` Vitest runs in `post-worker` / `post-fixer`. |
| `site_check_prefixes` | `list[str]` | `[]` | Path prefixes that trigger `pnpm site:check` when touched. |
| `e2e_dir` | `string` | `""` | Repo-relative Playwright E2E root (defaults to `"e2e"` in the shard runner when empty). |
| `e2e_env_prefix` | `string` | `""` | Prefix for shard env vars (`<prefix>WEB_PORT`, `<prefix>API_PORT`, `<prefix>STATE_FILE`; defaults to `"E2E_"`). |
| `e2e_state_dir` | `string` | `""` | Directory for per-shard state JSON files (defaults to `".e2e-run"`). |

### `[env]`

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `test_env` | `table[str, str]` | `{}` | Default environment variables (`[env.test_env]`) injected via `setdefault` into subprocesses. |
| `digest_prefix` | `string` | `""` | Environment variable prefix hashed into worktree digests without storing raw values (top-level alias: `env_digest_prefix`). |

### `[impact]`

All `[impact]` keys are also accepted at the top level for backward compatibility.

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `lifespan_hub_modules` | `list[str]` | `[]` | Dotted Python composition/lifespan hubs excluded from reverse-import BFS expansion while still triggering smoke tests. |
| `always_run_audits` | `list[str]` | `[]` | Repo-relative pytest files always included in Stage 2 (`impact`). |
| `hub_wiring_smoke_tests` | `list[str]` | `[]` | Smoke tests added when a file in `barrel_hub_modules` or `lifespan_hub_modules` is touched. |
| `lifespan_pg18_smoke_tests` | `list[str]` | `[]` | Integration smoke tests added when a path containing `"lifespan"` is touched. |
| `connector_protocol_tests` | `list[str]` | `[]` | Tests added when a path containing `"connector"` (case-insensitive) is touched. |

### `[tier1_domain_specs]`

Maps arbitrary domain names to lists of normalized repo-relative path substrings:

```toml
[tier1_domain_specs]
auth_iam = ["my_app/routers/auth.py", "my_app/permissions/"]
payments = ["my_app/billing/"]
```

A file matches a domain when any configured substring appears in its normalized POSIX path.

### `[[extra_static_checks]]` & `[[extra_pre_merge_checks]]`

Declarative check extensions (`ExtraCheckSpec`) appended to Stage 1 (`static`) or `gate --profile pre-merge`:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `name` | `string` | *(required)* | Unique check name (duplicates of existing gate names are skipped). |
| `command` | `list[str]` | *(required)* | Command argv. Supports `{python}`, `{pnpm}`, and `{node}` placeholders expanded from `ToolchainEnv`. |
| `required_path` | `string` | `None` | Optional repo-relative file/directory; the check is skipped if absent. |
| `trigger_prefixes` | `list[str]` | `[]` | Optional path prefixes; when non-empty, runs only if a touched file matches. |
| `timeout_s` | `int` | `120` | Per-check timeout in seconds (minimum `1`). |

### `[lint_tests]`

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `min_mocks` | `int` | `3` | Minimum mock count before mock-ratio checking triggers (minimum `1`). |
| `mock_ratio` | `float` | `2.0` | Maximum mocks-to-assertions ratio (minimum `0.1`). |
| `min_tautological_mocks` | `int` | `3` | Minimum mock count for tautological mock-only assertion detection (minimum `1`). |
| `story_test_roots` | `list[str]` | `["tests"]` | Roots scanned for legacy `test_story_*` filenames. |
| `fast_suite_roots` | `list[str]` | `["tests/unit", "tests/security", "tests/evals"]` | Roots scanned for forbidden `create_app()` / lazy-app / `app.openapi()` usage. |
| `exempt_factory_files` | `list[str]` | `[]` | Repo-relative test files exempted from fast-suite app-factory checks. |
| `forbidden_app_factories` | `list[str]` | `["create_app"]` | Factory function names disallowed in fast suites. |
| `lazy_app_modules` | `list[str]` | `[]` | Module names flagged if imported/used directly in fast suites. |
| `api_app_dir` | `string` | `""` | API app directory used by route-guard scanning. |
| `api_src_root` | `string` | `""` | API source root used by route-guard scanning. |
| `api_module_prefix` | `string` | `""` | Python module prefix for API router discovery. |
| `route_guard_tokens` | `list[str]` | `[]` | Auth/access-guard tokens required on workspace/run routes. |
| `e2e_dir` | `string` | `""` | Override Playwright E2E directory for E2E hygiene checks (falls back to top-level/workspace `e2e_dir`). |
| `ts_test_roots` | `list[str]` | `[]` | TypeScript test roots for proportionality reporting. |
| `prod_py_roots` | `list[str]` | `[]` | Python production roots for proportionality reporting. |
| `prod_ts_roots` | `list[str]` | `[]` | TypeScript production roots for proportionality reporting. |

### `[finops]`

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `wtu_per_story_target` | `float` | `3790000.0` | Target weighted token units (WtU) per story. |
| `deep_share_baseline_pct` | `float` | `6.1` | Historical deep-tier share baseline (%). |
| `deep_share_cap_pct` | `float` | `7.0` | Compliance cap on deep-tier share (%). |
| `root_peak_target` | `int` | `180000` | Target peak context tokens for root conversations. |
| `root_peak_hard_cap` | `int` | `220000` | Hard ceiling for root conversation peak context tokens. |
| `plan_peak_target` | `int` | `60000` | Target peak context tokens during planning phase. |
| `plan_turns_target` | `int` | `12` | Target turn count during planning phase. |
| `coordinator_turns_cap` | `int` | `45` | Soft turn cap before rotating orchestrator/closure context. |
| `exec_turns_hard_cap` | `int` | `65` | Hard turn ceiling for execution sessions. |
| `q08b_git_wtu_cap` | `float` | `350000.0` | WtU cap for isolated post-close git housekeeping sessions. |
| `dup_read_rate_cap` | `float` | `0.05` | Maximum duplicate `read_file` rate (`5%`). |
| `verbose_output_threshold` | `int` | `1500` | Output token threshold flagging verbose turns in forensics. |
| `model_catalog_path` | `string` | `""` | Optional path to a `model-catalog.toml` file (relative to repo root or absolute). |

### `[architecture]`

Parameters injected into rendered `_bmad/custom/` review overrides by `eng-sync --bmad`:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `lens_id` | `string` | `"arch-review"` | Lens identifier rendered into review configs. |
| `lens_name` | `string` | `"Architecture & Security Review (pro)"` | Display name for the architecture review lens. |
| `doc_path` | `string` | `""` | Primary architecture document path referenced by the reviewer. |
| `dag_rule` | `string` | `""` | Allowed dependency DAG rule (e.g. `"core <- adapters <- api"`). |
| `security_invariants` | `list[str]` | `[]` | Security invariants audited during architecture review. |
| `rule_prefix` | `string` | `""` | Governance rule ID prefix checked in quick review (e.g. `"R-CORE-*"`). |
| `layer_docs` | `list[str]` | `[]` | Optional layer documentation paths referenced by quick review. |

### `[closure]`

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `tlr_dir` | `string` | `"docs/implementation-artifacts/tech-lead-reports"` | Output directory for Tech Lead Reports. |
| `tlr_index_file` | `string` | `""` | Optional catalog/index file path staged alongside TLR commits when `commit_tlr = true`. |
| `commit_tlr` | `bool` | `false` | Controls whether rendered Step 9 instructions stage and commit generated TLR files. |
| `generated_commit_files` | `list[str]` | `[]` | Allowlist of modified tracked generated files permitted in rendered Step 9 commits. |
| `ticket_root` | `string` | `"_bmad-output"` | Root directory for ticket artifacts referenced in rendered playbooks. |
| `post_tlr_steps` | `list[ExtraCheckSpec]` | `[]` | Configured via `[[closure.post_tlr_steps]]`; executed sequentially by `close-story` after `generate-tlr`. |

### `[[review.extra_lenses]]`

Appends custom review lenses to rendered `_bmad/custom/bmad-review.toml`:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `code` | `string` | *(required)* | Unique lens code. |
| `name` | `string` | *(required)* | Human-readable lens name. |
| `applies_to` | `string` | `"code"` | Target surface for the lens. |
| `when` | `string` | `""` | Trigger condition description. |
| `checklist` | `list[str]` | `[]` | Numbered checklist items included in the lens instruction. |

### `[ide]` & `[[ide.project_skills]]`

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `cli_prefix` | `string` | `""` | Prefix prepended to `eng-*` commands in `eng-sync --bmad` overrides when `--cli-mode path` is used. |
| `project_skills` | `list[ProjectSkillSpec]` | `[]` | Configured via `[[ide.project_skills]]`; generates declarative `SKILL.md` stubs in the synced IDE skill directories. |

Each `[[ide.project_skills]]` entry accepts: `name` *(required)*, `description` *(required)*, `doc_path` (`""`), and `commands` (`[]`).

---

## Environment Variables

| Variable | Consumed By | Purpose |
| --- | --- | --- |
| `ENG_GUARDRAILS_VENV` | `core/env.py` | Fallback virtual environment path when `<repo>/.venv` does not exist. |
| `ENG_GUARDRAILS_TRANSCRIPTS_DIR` | `eng-finops`, `agent_token_report`, `close-story`, `eng-tlr` | Directory containing agent conversation JSONL transcripts. |
| `ENG_GUARDRAILS_BUDGET_MAX_UNIT_TEST_S` | `core/budgets.py` | Positive float override for per-unit-test duration cap (`CLI > env > config`). |
| `ENG_GUARDRAILS_ORCHESTRATOR_CONV_ID` | `core/close_story_helpers.py` | Comma-separated shared `run_workflow` orchestrator UUID(s) rejected from per-story `close-story` attribution. |
| `ENG_GUARDRAILS_INTEGRATION_WORKERS` | `core/stage_full_helpers.py` | Override xdist worker count for impacted PG18 integration tests (clamped to `1..8`). |
| `ENG_GUARDRAILS_MODEL_CATALOG` | `core/model_catalog.py` | Override path to `model-catalog.toml`. |
| `ENG_GUARDRAILS_SPEC` | `bmad-module/scripts/eng_guardrails_cli.py` | Override `uvx --from <spec>` package spec (defaults to `git+https://github.com/rom1es/eng-guardrails@v0.2.0`). |
| `ANTIGRAVITY_CONVERSATION_ID` | `eng-finops`, `agent_token_report`, `close-story`, `eng-tlr` | Ambient active conversation UUID (auto-excluded in `--current-worktree` / project audits; filtered if it is a workflow orchestrator). |
| `GITNEXUS_API_URL` | `core/gitnexus_client.py` | Optional GitNexus endpoint (`unix:`, `tcp://`, or `http://`) queried with a 500 ms budget before local AST fallback. |
| `DEBUG_PRINT_LIMIT` | `core/gate_runner.py`, `core/runner_exec.py` | Set via `setdefault("DEBUG_PRINT_LIMIT", "1000")` inside gate and runner subprocesses. |
| `CONFIDENTIALITY_SCRUB_TERMS` | `tests/test_confidentiality_scrub_hygiene.py` | Comma-separated terms forbidden across git-tracked filenames and text files. |
| `<e2e_env_prefix>WEB_PORT` | `stacks/typescript/playwright_shards.py` | Dynamic per-shard web port (`base_web_port + shard_index`, default prefix `E2E_`, base `3101`). |
| `<e2e_env_prefix>API_PORT` | `stacks/typescript/playwright_shards.py` | Dynamic per-shard API port (`base_api_port + shard_index`, default prefix `E2E_`, base `8100`). |
| `<e2e_env_prefix>STATE_FILE` | `stacks/typescript/playwright_shards.py` | Dynamic per-shard state file path (`<e2e_state_dir>/e2e-stack-state-shard-<idx>.json`). |
| `PLAYWRIGHT_JSON_OUTPUT_NAME` | `stacks/typescript/playwright_shards.py` | Set per shard to `playwright-results-shard-<idx>.json`. |
