# Quality Gates & Stack Adapters

`eng-guardrails` combines a staged verification runner, independent zero-trust gate profiles, deep Python quality analyzers, a fail-closed TypeScript Playwright shard runner, and an extensible `StackAdapter` protocol.

## Staged Execution Model

| Stage | Scope | Caching / Receipt |
| --- | --- | --- |
| `static` | Autofixes touched `.py` files (`ruff format`, `ruff check --fix`), then runs check-only gates (`ruff-check`, `ruff-format`, `mypy --strict`, `lint-imports`, `rules-lint`, `governance-lint`, `lint-tests`, optional scripts, impacted TS `lint` + `typecheck`, `lint-spine`, conditional `site:check`/`ds:check`, `[[extra_static_checks]]`, `detect-secrets`). | Worktree digest receipt `static` (skipped when `--files` scopes the run). |
| `impact` | AST reverse-import BFS, router-prefix matching, migration/lifespan/connector triggers, and `vitest related` on impacted TS packages. Supports `--maxfail` and `--explain`. | Uses active bounce state if present. |
| `full` | Coupled `tests/unit` + `tests/evals|security|contract|conformance` + impacted PG18 `tests/integration` under parallel coverage, then `coverage combine`, `coverage xml`, `diff-cover`, Tier-1 branch coverage, full Vitest packages, and optional docs/site closure (`--skip-docs-site`). | Granular code-digest receipts `full-unit`, `full-pg18`, `full-diff-cover`, `full-vitest`, and `full` (bound to `base_rev`, `skip_docs_site`, and `coverage_xml_sha256`). |
| `all` | Runs `static`, then `impact`, then `full` in sequence. | Each stage honors its own receipt and bounce rules. |
| `fuzz` | Runs slow Schemathesis contract fuzz tests (`tests/contract -m contract_fuzz`). | Uncached. |
| `budget` | Raw `--no-cov` wall-time limits (`120s` for `tests/unit`, `45s` for `evals_security_contract`) plus per-unit-test JUnit duration cap (`CLI > ENG_GUARDRAILS_BUDGET_MAX_UNIT_TEST_S > .guardrails.toml / scripts/test_budgets.json`). Re-verifies up to `15` parallel outliers serially (`-n 0`) to eliminate contention false positives, and flags stale allowlist IDs. | Code-digest receipt `budget` (disabled when CLI or env override is set). |

### Deterministic Gate Profiles (`eng-check gate`)

Gate verdicts are written atomically to `.agent_check/gate_verdict.json` independently of worker narratives. Passing `--worker-finish <json>` records whether the worker claimed pass while the gate failed (`worker_claim_contradicted`).

- **`post-worker` and `post-fixer`:**
  - `ruff-check`, `ruff-format`, touched-target `mypy --strict`, `lint-tests`, `english-dev-audit` (`tests/unit/test_i18n_backend_catalog_and_english_dev_audit.py`), and `no-manual-app-state-audit` (`tests/unit/test_integration_no_manual_app_state_audit.py`).
  - Impacted TypeScript package `typecheck` (transitively adding `ts_web_package` when configured) and UI Vitest audit tests (`*-audit.test.ts(x)`) when `ts_ui_roots` files change.
  - Conditional `site-check` when touched paths match `site_check_prefixes`.
  - When `--story-id` is set, evaluates stateful `fixer-guard` caps.
- **`pre-merge`:**
  - Full `python_pkg_roots` `mypy --strict`, `lint-imports`, `lint-spine` (if `scripts/lint_spine.py` and `docs/architecture` exist), `rules-lint`, `governance-lint`, optional scripts (`fixture-index`, `implementation-docs`, `openapi-check`, `vitest-openapi-mocks`), `site-check` (unless `--skip-docs-site`), and `[[extra_pre_merge_checks]]`.
  - Coverage enforcement: `coverage-gate` (`--mode enforce --touched-only --fail-on-missing`) and `diff-cover --fail-under=<diff_cover_min>`.
- **`pre-merge-fast` Reuse Pattern:**
  1. Run `eng-check gate --profile pre-merge --base-rev <sha> --skip-coverage` to persist digest-verified non-coverage results to `.agent_check/pre_merge_fast_verdict.json`.
  2. After `full` generates `.agent_check/coverage.xml`, run `eng-check gate --profile pre-merge --base-rev <sha> --reuse-fast-verdict`. If `worktree_digest`, `base_rev`, `skip_docs_site`, exact command list, and exit codes all match, non-coverage checks are reused fail-closed and only `coverage-gate` and `diff-cover` execute.

---

## Python Stack Deep Dive (`src/eng_guardrails/stacks/python/`)

### AST Impact Selection (`impact.py`)

`select_impacted_targets()` builds a reverse Python import graph across `pyproject.toml` source roots and `tests/`:

- Seeds from touched `.py` files (excluding modules in `barrel_hub_modules` and `lifespan_hub_modules` from BFS expansion so hub edits do not pull in the entire test suite).
- When a composition hub is touched, adds `hub_wiring_smoke_tests`.
- Stops reverse traversal at public FastAPI router modules (`APIRouter(...)`) after collecting their direct tests.
- Extracts static path chunks from `APIRouter(prefix=...)` and route decorators (`@router.get/post/put/patch/delete/options/head(...)`), selecting tests referencing matching route literals (ignoring generic prefixes `/`, `/api`, `/api/v1`, `/api/v2`).
- Triggers `tests/integration/db/test_alembic_migrations_*.py` on `infra/migrations/` changes, `lifespan_pg18_smoke_tests` on paths containing `"lifespan"`, and `connector_protocol_tests` on paths containing `"connector"`.
- Maps touched files under `[workspace].ts_packages` to `vitest related` inputs.

### Combined Unit + PG18 `diff-cover` (`coverage_gate.py`)

- Writes `.agent_check/cov_hook/sitecustomize.py` calling `coverage.process_startup()` and sets `COVERAGE_PROCESS_START=<repo>/pyproject.toml` and `COVERAGE_FILE=<repo>/.coverage` so `pytest-xdist` workers collect coverage seamlessly.
- Builds `.agent_check/diff_cover.patch` for changed `.py` files under `packages/`, `apps/`, and `scripts/` (including untracked `.py` files via `git diff --no-index`).
- Scales PG18 integration workers adaptively: `4` workers below `24` impacted tests, `6` workers at `>= 24`, clamped to `1..8` (overridable via `ENG_GUARDRAILS_INTEGRATION_WORKERS`).
- Combines parallel `.coverage.*` shards, generates `.agent_check/coverage.xml`, enforces `diff-cover --fail-under=<diff_cover_min>`, and invokes Tier-1 branch evaluation.

### Tier-1 Risk Branch Coverage (`tier1_risk.py`)

Evaluates Cobertura XML branch rates (`line-rate` fallback when `branch-rate` is absent) per module matching `[tier1_domain_specs]`:

- Default target: `tier1_branch_min = 80.0%`.
- Hard per-module floor: `TIER1_ABSOLUTE_MODULE_FLOOR_PERCENT = 70.0%` (clamped to `target_percent` if target is lower).
- Standalone CLI supports `--mode report-only|enforce`, repeatable `--enforce-domain`, `--touched-only --base-rev`, and `--fail-on-missing`.

### `mutmut` Ephemeral Mutation Gate & Batch Triage (`mutmut_gate.py`, `_mutmut_ephemeral.py`, `mutmut_batch.py`)

- Stages an isolated temporary workspace under `.agent_check/tmp/mutmut-*` with a symlinked `src/` directory, generated `pyproject.toml`, and `eng_guardrails.stacks.python.mutmut_pytest_plugin` so the working tree stays clean (auto-deleted unless `--keep-mutants` is passed).
- Fails closed when:
  - `suspicious > 0` (unknown statuses fold into `suspicious`),
  - `killed + survived == 0`,
  - `score_percent < min_score`,
  - any new survivor appears relative to `--baseline-survivors`.
- Emits Tier-1 survivor triage reports (`--triage-report`) classified against `[tier1_domain_specs]`.
- Sequential `--batch <manifest.json>` schema:

```json
{
  "story_id": "story-1.2",
  "targets": [
    {
      "package": "apps/api",
      "only_mutate": ["src/my_app/auth.py"],
      "test_selection": ["tests/unit/test_auth.py"],
      "baseline_path": null,
      "min_score": 75.0,
      "max_children": 2
    }
  ]
}
```

Batch execution writes consolidated results to `.agent_check/tmp/mutmut-results-<story_id>.json` (auto-discovered by `close-story` and rendered into the Tech Lead Report by `eng-tlr`).

### Test Quality Linter (`eng-lint-tests`)

Runs in strict mode by default (or legacy `--ratchet` mode using `scripts/lint_tests_ratchet.json`, refreshable via `--generate-baseline`):

| Tag | What It Enforces |
| --- | --- |
| `[fake-sql]` | Blocks fake SQL engines in `tests/unit` (zero allowlist in `--strict`). |
| `[story-filename]` | Blocks new `test_story_*` files (prefer `@pytest.mark.story(...)`). |
| `[removed-assert]` | Flags removed assertions in test diffs unless covered by `mutmut_verified_consolidations` (or `redundancy_audit_exempt_files` in `--ratchet`). |
| `[unguarded-route]` | Flags workspace/run routes missing configured `route_guard_tokens`. |
| `[no-assertion]` | Flags Python test functions lacking assertions. |
| `[no-throw-marker]` | Enforces zero-allowlist keyword syntax on `@pytest.mark.no_throw_invariant(reason="...", category="idempotence"|"parser_acceptance")`. |
| `[over-mocked]` | Flags tests violating `min_mocks` (default `3`) and `mock_ratio` (default `2.0`). |
| `[tautological-mock]` | Flags tests creating `>= min_tautological_mocks` (default `3`) mocks with mock-only assertions. |
| `[coverage-padding]` | Flags filenames matching `_(cov|coverage)(_|.)` or functions matching `for_\d+_coverage` / `for_coverage` / `coverage_branches`. |
| `[e2e-sleep]` | Blocks new `waitForTimeout()` calls in Playwright E2E specs. |
| `[e2e-only]` | Zero-allowlist ban on `.only()` in Playwright E2E specs. |
| `[e2e-skip]` | Blocks untracked `.skip()` / `.fixme()` calls unless annotated with `TODO(<key>)` or `ACTION_ITEM-<id>`. |
| `[fast-suite-app]` | Blocks direct `create_app()`, `lazy_app_modules`, and `app.openapi()` calls inside `fast_suite_roots` (except `exempt_factory_files`). |
| `[quarantine]` | Fail-closed validation of `scripts/test_quarantine.json` (`schema_version = 1`, non-placeholder `owner`, ticket regex, ISO `YYYY-MM-DD` `expires_on` >= today) plus scanning for unregistered `@pytest.mark.quarantine` and Playwright `@quarantine`/flake skips. |

Every run also prints `INFO [lint-tests] proportionality: test_loc=... prod_loc=... ratio=...`.

### Dynamic-Context Coverage Redundancy Audit (`test_redundancy_audit.py`)

Analyzes SQLite `.coverage` databases recorded with `--cov-context=test`:

- Lists zero-unique test contexts contributing no exclusive lines or branch arcs.
- `--save-baseline <file.json>` snapshots covered production arcs and lines.
- `--verify-against <file.json>` fails with exit `1` if any production module loses covered arcs or lines (supports repeatable `--scope-prefix` and `--ignore-module`).

For repository-wide diagnostics, `python -m eng_guardrails.stacks.python.run_test_audit` orchestrates `lint-tests`, redundancy audit, fixture/rules checks, pytest inventory, integration container scans, static TS test metrics, Vitest, Playwright `--list`, optional `mutmut`, and a consolidated dump under `audit-artifacts/latest/`.

---

## TypeScript Stack (`src/eng_guardrails/stacks/typescript/`)

- **Workspace package resolution:** `resolve_packages()` delegates to `resolve_ts_packages()` using `[workspace].ts_packages` filters to route touched `.ts`/`.tsx`/`.js`/`.mjs`/`.json`/`.css` files to targeted `pnpm --filter <pkg> lint|typecheck` commands (selecting all packages on `package.json`, `pnpm-lock.yaml`, or `turbo.json` changes).
- **Fail-closed Playwright shard runner (`playwright_shards.py`, invoked via `eng-check e2e-shards`):**
  - Discovers `.spec.ts` files under `e2e_dir` (default `"e2e"`), honoring optional `--spec-scope` files, directories, or globs confined to `e2e_dir`.
  - Partitions specs deterministically via round-robin across `--shards` (or uses native `--shard=<i>/<n>` when invoked programmatically with `use_native_shard=True`).
  - Isolates each shard via `<e2e_env_prefix>WEB_PORT` (`3101 + idx`), `<e2e_env_prefix>API_PORT` (`8100 + idx`), `<e2e_env_prefix>STATE_FILE`, and `PLAYWRIGHT_JSON_OUTPUT_NAME=playwright-results-shard-<idx>.json`.
  - Runs with `--retries=0 --reporter=json` and bounded subprocess timeouts (`--shard-timeout-s`, default `600s`).
  - Parses every shard JSON report and fails closed if any shard exits non-zero, times out, produces a missing/malformed report, reports failing tests, or omits any expected spec (`missing_specs` non-empty).
  - Writes atomic verdict JSON to `.agent_check/e2e_shards_verdict.json`.

---

## Adding a New `StackAdapter`

1. Create `src/eng_guardrails/stacks/<lang>/__init__.py` implementing the 12 methods of `StackAdapter` defined in `src/eng_guardrails/core/stack_adapter.py`:
   - `name: str`
   - `static(repo_root, *, files=None, **kwargs)`
   - `test(repo_root, *, targets=None, **kwargs)`
   - `coverage(repo_root, *, coverage_xml=None, base_rev=None, **kwargs)`
   - `impact(repo_root, *, files=None, **kwargs)`
   - `autofix(env_info, files, sub_env)`
   - `build_diff_cover_patch(repo_root, *, out_path, base_rev=None)`
   - `prepare_coverage_env(repo_root, base_env)`
   - `cleanup_coverage_artifacts(repo_root)`
   - `resolve_impacted_integration_tests(repo_root, *, base_rev=None)`
   - `resolve_branch_touched_files(repo_root, *, base_rev=None)`
   - `resolve_packages(repo_root, touched_files, *, force_all=False, ts_filters=None)`
   - `run_e2e_shards(env_info, **kwargs)`
2. Add a lazy loader function in `src/eng_guardrails/__init__.py` and call `register_stack_adapter("<lang>", _load_<lang>_adapter)`.
3. Keep all `src/eng_guardrails/core/` modules free of direct imports from `eng_guardrails.stacks`.
4. Add `eng_guardrails.stacks.<lang>` to `tool.setuptools.packages` in `pyproject.toml`.
5. Run the isolation suite to verify:
   ```bash
   .venv/bin/pytest tests/test_core_stacks_isolation.py tests/test_s5_package_isolation.py -q
   ```
