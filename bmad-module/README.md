# `bmod-eng-guardrails`

Portable BMAD v7.3.0 adapter module that dispatches deterministic, zero-LLM-token checks to the `eng-guardrails` package (`eng_guardrails.core` and `eng_guardrails.stacks`).

## Subcommands (`scripts/eng_guardrails_cli.py`)

`preflight | scout | gate | lint-tests | lint-rules | lint-governance | lint-spine | budget | stage-diff | token-report | generate-tlr`

Run with `--list` to inspect the underlying module mapping for each subcommand.

## Execution Fallback Chain

For each subcommand, `scripts/eng_guardrails_cli.py` resolves the runner in order:

1. Host-repo script (for `lint-spine`, dispatches to `<repo>/scripts/lint_spine.py`).
2. Vendored source directory `<repo>/eng_guardrails/src` via `<repo>/.venv/bin/python -m ...`.
3. Installed `eng_guardrails.core` package in `<repo>/.venv/bin/python` (or `python3`).
4. Console entrypoint on `PATH` (`eng-scout`, `eng-check`, `eng-lint-tests`, `eng-tlr`).
5. `uvx --from <spec>` using `ENG_GUARDRAILS_SPEC` (defaults to `git+https://github.com/rom1es/eng-guardrails@v0.2.0`).

## Integration with `eng-sync`

Use `eng-sync` to copy this module (excluding `templates/`) into your local IDE skills directory and render all 8 BMAD v7.3.0 override files and playbooks into `_bmad/custom/`:

```bash
eng-sync --ide antigravity --bmad
```

Pass `--cli-mode uvx` to emit pinned `uvx` invocations in rendered overrides, `--check` to detect drift, and `--clean` to remove only manifest-owned files (preserving upstream BMAD skills and `*.user.toml` overrides).

## Configuration (`guardrails_config.py`)

Threshold and selector overrides live in `.guardrails.toml` (see [`assets/eng-guardrails.example.toml`](assets/eng-guardrails.example.toml)) or `_bmad/custom/eng-guardrails.toml` / `[modules.eng-guardrails]` in `_bmad/custom/config.toml`.

Resolution order: explicit `--config` -> `.guardrails.toml` -> `_bmad/custom/eng-guardrails.toml` -> `_bmad/custom/config.toml` -> `_bmad/config.toml` -> generic defaults.

See [`docs/ide-and-bmad-integration.md`](../docs/ide-and-bmad-integration.md) for the full integration guide.
