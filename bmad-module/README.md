# `bmod-eng-guardrails`

Portable BMAD v7.2 adapter module that dispatches deterministic, zero-LLM-token checks to the `eng-guardrails` package (`eng_guardrails.core` and `eng_guardrails.stacks`).

## Subcommands (`scripts/eng_guardrails_cli.py`)

`preflight | scout | gate | lint-tests | lint-rules | lint-governance | lint-spine | budget | stage-diff | token-report | generate-tlr`

## Configuration (`guardrails_config.py`)

Threshold and selector overrides live in `.guardrails.toml` (see `assets/eng-guardrails.example.toml`) or `_bmad/custom/eng-guardrails.toml` / `[modules.eng-guardrails]` in `_bmad/custom/config.toml`, loaded by `eng_guardrails.core.guardrails_config`.
Resolution order: explicit `--config` -> `.guardrails.toml` -> `_bmad/custom/eng-guardrails.toml` -> `_bmad/custom/config.toml` -> `_bmad/config.toml` -> generic defaults.
