# eng-guardrails

Stack-agnostic engineering guardrails, FinOps token forensics, AST search/scout, and test-quality verification CLI. Designed to run out-of-band via pinned `uvx` invocations with zero runtime dependencies.

## Quick Start (`uvx`)

Run directly against any repository without adding `eng-guardrails` to the target project's `pyproject.toml` or lockfile:

```bash
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.1.0 eng-check --help
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.1.0 eng-search --pattern "def main" --path src
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.1.0 eng-scout --help
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.1.0 eng-finops --help
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.1.0 eng-lint-tests --help
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.1.0 eng-tlr --help
```

Pin to an immutable release tag (such as `@v0.1.0`) or commit SHA in CI workflows.

## CLI Entrypoints

| Command | Purpose |
| --- | --- |
| `eng-check` | Deterministic verification gates (`static`, `impact`, `full`, `gate`, `stage-diff`, `budget`, `close-story`) |
| `eng-search` | Bounded regex search with automatic noise-directory exclusions |
| `eng-scout` | Compact AST symbol and line-range scout packs |
| `eng-finops` | Reproducible FinOps token/cache-cliff forensic audits |
| `eng-lint-tests` | Test-quality ratchet checks (anti-padding, mock ratio, coverage audit) |
| `eng-tlr` | Automated engineering closure report generator |

## Configuration (`.guardrails.toml`)

Configure thresholds, stacks, exclusions, Tier-1 domain specs, and FinOps baselines in `.guardrails.toml` at the target repository root. See [`bmad-module/assets/eng-guardrails.example.toml`](bmad-module/assets/eng-guardrails.example.toml) for a minimal template.

Environment variables:

- `ENG_GUARDRAILS_TRANSCRIPTS_DIR` — Optional transcript directory for FinOps audits.
- `ENG_GUARDRAILS_BUDGET_MAX_UNIT_TEST_S` — Optional override for max unit test duration.
- `ENG_GUARDRAILS_ORCHESTRATOR_CONV_ID` — Optional orchestrator conversation ID exclusion.
- `ENG_GUARDRAILS_INTEGRATION_WORKERS` — Optional integration worker count override.

## Repository Layout

- `src/eng_guardrails/core/` — Stack-agnostic engine (config, receipts, bounded exec, FinOps, scout, search, gates, TLR generation).
- `src/eng_guardrails/stacks/` — Stack adapters (`python`, `typescript`) behind the `StackAdapter` protocol.
- `skills/` — Single canonical skills directory (`finops-audit`, `run-epic`, `bugfix`, `export-commit-context`).
- `plugin/` — Antigravity Plugin bundle (`plugin.json`, `rules/AGENTS.md`, `hooks.json`, `skills -> ../skills` symlink).
- `bmad-module/` — Thin BMAD v7 adapter module (`bmod.toml` with `skills = []`, `assets/rules-generic.toml`, CLI dispatcher).
- `tests/` — Standalone unit test suite.

## Local Development

```bash
uv sync --all-extras
uv run ruff check .
uv run ruff format --check .
uv run mypy --strict src/eng_guardrails
uv run pytest -q
uv build
```

## License

Licensed under the [Apache License 2.0](LICENSE).
