# Architecture & Core Invariants

`eng-guardrails` separates a stack-agnostic, zero-dependency engine (`src/eng_guardrails/core/`) from pluggable language and framework adapters (`src/eng_guardrails/stacks/`) behind a Dependency Inversion Principle (DIP) protocol.

## Layered Architecture

```mermaid
flowchart TD
    subgraph Entry["Entrypoints & Distribution"]
        CLI["cli.py (9 console scripts)"]
        BMADCLI["bmad-module/scripts/eng_guardrails_cli.py"]
    end

    subgraph Core["src/eng_guardrails/core/ (Zero deps, no stacks imports)"]
        CFG["Config & Toolchain (guardrails_config, schema, workflow_schema, env)"]
        EXEC["Bounded Exec & Receipts (bounded_exec, receipts, bounce, stage_full_helpers)"]
        RUN["Staged & Gate Runners (agent_check, stages, gate_runner, gate_contracts, gate_fast_verdict, budgets)"]
        LIFE["Story Lifecycle (preflight_story_scope, finops_helpers, stage_diff, fixer_guard, close_story, generate_story_tlr)"]
        INTEL["Code Intel (agent_search, scout_pack, gitnexus_client)"]
        FIN["FinOps Telemetry (agent_finops_audit, agent_token_report, model_catalog)"]
        SYNC["Local Materializer (ide_sync, bmad_render)"]
    end

    subgraph DIP["DIP Boundary"]
        PROTO["core/stack_adapter.py (StackAdapter Protocol & lazy registry)"]
    end

    subgraph Stacks["src/eng_guardrails/stacks/"]
        PY["stacks/python (PythonStackAdapter: static, impact, coverage, tier1, lint_tests, mutmut, redundancy)"]
        TS["stacks/typescript (TypeScriptStackAdapter: resolve_packages, playwright_shards)"]
    end

    subgraph Assets["Single-Source Bundled Assets"]
        SKILLS["skills/ (eng_guardrails._bundled_skills & plugin/skills symlink)"]
        BMAD["bmad-module/ (eng_guardrails._bundled_bmad)"]
    end

    CLI --> RUN
    CLI --> INTEL
    CLI --> FIN
    CLI --> SYNC
    CLI --> PY
    BMADCLI --> Core
    BMADCLI --> PY

    RUN --> CFG
    RUN --> EXEC
    RUN --> PROTO
    LIFE --> CFG
    LIFE --> EXEC
    LIFE --> PROTO
    INTEL --> PROTO
    FIN --> CFG
    SYNC --> CFG
    SYNC --> Assets

    PROTO -. lazy register .-> PY
    PROTO -. lazy register .-> TS
```

`src/eng_guardrails/__init__.py` registers lazy loader functions for `"python"` and `"typescript"` via `register_stack_adapter`. Adapter modules are imported only when `get_stack_adapter(name)` is called at runtime.

## Core Invariants

### 1. Zero Runtime Dependencies

`pyproject.toml` declares `dependencies = []` and `requires-python = ">=3.12"`. Every module in `src/eng_guardrails/core/` relies strictly on the Python standard library. Optional extras exist solely for consumers or contributors:

- `[python]`: `coverage>=7.0`, `diff-cover>=9.0` (used inside the target repository's virtual environment for combined coverage gates).
- `[dev]`: `pytest`, `pytest-xdist`, `coverage`, `diff-cover`, `ruff`, `mypy`.

### 2. Strict `core` / `stacks` Isolation

No module under `src/eng_guardrails/core/` may import from `eng_guardrails.stacks`. All cross-layer calls go through `core/stack_adapter.py` (`StackAdapter` runtime-checkable `Protocol`).

This invariant is enforced continuously by automated tests:

- `tests/test_core_stacks_isolation.py` parses the AST of every file in `src/eng_guardrails/core/` and verifies in a fresh Python process that importing core orchestration modules loads zero `eng_guardrails.stacks` modules.
- `tests/test_s5_package_isolation.py` verifies that `src/eng_guardrails/` never references `sys.executable`, never imports host `scripts.*`, satisfies privacy checks, and preserves single-source `skills/` and `bmad-module/` layouts.

### 3. Host-Repository Subprocess Execution (`ToolchainEnv`)

`eng_guardrails.core.env` never runs target-repository checks under `eng-guardrails`'s own Python interpreter. Instead, `resolve_toolchain_env(repo_root)` constructs an immutable `ToolchainEnv`:

- **Virtual environment discovery:** checks `<repo>/.venv/bin/python` first, then the `ENG_GUARDRAILS_VENV` environment variable. Fails with `RuntimeError` if neither exists.
- **`PYTHONPATH` assembly:** merges `pyproject.toml` paths from `[tool.pytest.ini_options].pythonpath`, `[tool.setuptools.packages.find].where`, and `uv` workspace member `src/` directories (plus the repo root and `eng_guardrails` package root).
- **Binary resolution:** binds `python_bin`, `ruff_bin`, `mypy_bin`, and `lint_imports_bin` inside `venv_dir/bin/`, and locates `pnpm` and `node` on `PATH`.
- **Subprocess env (`subprocess_env()`):** prepends `venv_dir/bin` to `PATH`, injects configured `[env.test_env]` values via `setdefault`, and prepends `<repo>/eng_guardrails/src` to `MYPYPATH` when present in-repo.

### 4. Bounded Subprocess Output & Raw Log Offloading (`bounded_exec.py`)

Agent context windows are protected by `run_bounded_command()`:

- **Hard output limits:** `MAX_STDOUT_LINES = 80` and `MAX_STDOUT_COLS = 200`. Head lines, an omission marker (`... (N lines omitted)`), optional tail lines, and a status/log footer are preserved.
- **Noise filtering:** drops repetitive React `act(...)` warnings, `--localstorage-file` / `localStorage` warnings, and verbose pytest/vitest session banners before bounding.
- **Raw log offloading:** writes the full unfiltered stdout and stderr to `.agent_check/logs/<label>-<YYYYMMDDTHHMMSSZ>-<pid>-<hex6>.log` and prints `LOG: <path>` in the footer.
- **Timeout & process-group cleanup:** executes each subprocess with `start_new_session=True`. On timeout, sends `SIGTERM` to the entire process group, waits `DEFAULT_KILL_GRACE_S = 10` seconds, escalates to `SIGKILL` if still alive, and returns exit code `124`.

### 5. Granular Worktree Receipts (`receipts.py`, `stage_full_helpers.py`)

Skippable stages record deterministic JSON receipts at `.agent_check/receipts/<stage>-<digest>.json`.

Two SHA-256 digests are computed:

| Function | Scope |
| --- | --- |
| `compute_worktree_digest` | All tracked files (`git ls-files --stage`), dirty/untracked file hashes, `.venv` `.dist-info` metadata (`Name:` / `Version:`), `pnpm-lock.yaml`, Python & Node versions, env vars matching `env_digest_prefix` (hashed, never stored raw), `PYTHONPATH`, and runner source digest (`eng_guardrails.__version__`, `.guardrails.toml`, repo `scripts/*.py`, ratchet/budget JSON) |
| `compute_code_digest` | Same inputs as above, excluding paths starting with `implementation_artifacts_prefix` so documentation-only updates do not invalidate `full` or `budget` receipts |

`SKIPPABLE_STAGES`: `static`, `budget`, `full`, `full-unit`, `full-pg18`, `full-vitest`, `full-diff-cover`.

Stage 3 (`full`) and its granular sub-receipts (`full-pg18`, `full-diff-cover`) enforce fail-closed validation:

- `full-pg18` and `full-diff-cover` bind `(code_digest, base_rev, coverage_xml_sha256)`.
- `full` additionally binds `skip_docs_site` (a receipt written with `skip_docs_site = true` can never satisfy a run requesting `skip_docs_site = false`) and `docs_digest`.
- A missing, empty, or hash-mismatched `.agent_check/coverage.xml` immediately invalidates receipt reuse.

### 6. Bounce Rules (`receipts.py`, `bounce.py`)

When a check fails, `record_failure_state()` persists `stage`, `failed_check`, `failed_tests`, `head_sha`, `non_docs_hashes`, and `docs_hashes` into `.agent_check/state/last_failure.json`.

On a subsequent `eng-check impact`, `full`, or `all` run (unless `--no-skip` is passed), `evaluate_bounce_rule()` selects one of three modes:

| `BounceDecision` | Condition | Behavior |
| --- | --- | --- |
| `NONE` | No active `last_failure.json` | Run the requested stage normally |
| `ONLY_FAILED_CHECK` | `head_sha` and `non_docs_hashes` match the snapshot | Re-run only the failing pytest files or failing suite |
| `STAGE1_STAGE2_AND_FAILED` | Code changed since the failure | Re-run `static` (Stage 1), `impact` (Stage 2), and then the failed target |

Failure state is cleared automatically via `clear_failure_state()` or `clear_failure_state_if_matches()` once the failing check passes.

## Single-Source Packaging

In `pyproject.toml`, setuptools maps the repository's canonical directories directly into the wheel without duplicating source files:

- `skills/` -> `eng_guardrails._bundled_skills` (also symlinked by `plugin/skills -> ../skills`)
- `bmad-module/` -> `eng_guardrails._bundled_bmad`
