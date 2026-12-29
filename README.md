# eng-guardrails

Stack-agnostic engineering guardrails, FinOps token forensics, AST/GitNexus scout and search, and test-quality verification CLI (`v0.2.0`, Python `>=3.12`).

Designed to run out-of-band against any repository without adding `eng-guardrails` to the target project's `pyproject.toml` or lockfile.

## Core Principles

- **Zero runtime dependencies:** `dependencies = []` in `pyproject.toml`. The `core/` engine runs purely on the Python standard library; optional target-repo tools (such as `coverage`, `diff-cover`, `ruff`, `mypy`, `pytest`, `mutmut`, or `playwright`) execute inside the host repository's virtual environment via `ToolchainEnv.python_bin`.
- **Fail-closed deterministic gates:** Gate verdicts are written atomically to JSON independently of agent self-reports, with SHA-256 worktree receipts, bounce rules, and strict exit codes.
- **Token-first bounded output:** Subprocess output is stripped of runner noise and capped at `80` lines by `200` columns; full raw logs are offloaded to `.agent_check/logs/`.
- **IDE- and methodology-agnostic repositories:** Consumer repos commit only `.guardrails.toml`. Local IDE skills and optional BMAD v7.3.0 overrides are materialized into gitignored directories via `eng-sync`.

## Quick Start

### Zero-Install (`uvx`)

Run directly from a pinned release tag without installing anything into your project:

```bash
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.2.0 eng-check --help
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.2.0 eng-search --pattern "def main" --path src
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.2.0 eng-scout --help
uvx --from git+https://github.com/rom1es/eng-guardrails@v0.2.0 eng-finops --help
```

### Daily & Agent Workflows (`uv tool install`, Recommended)

Install once so all nine `eng-*` binaries are available directly on `PATH` (faster startup and cleaner agent invocations):

```bash
uv tool install git+https://github.com/rom1es/eng-guardrails@v0.2.0
```

Pin CI workflows to an immutable release tag (such as `@v0.2.0`) or commit SHA.

## Documentation Map

| Guide | What It Covers |
| --- | --- |
| [Architecture & Core Invariants](docs/architecture.md) | Layered architecture diagram, DIP `StackAdapter` protocol, zero-dependency and isolation invariants, `ToolchainEnv`, bounded execution, receipts, and bounce rules |
| [Configuration Reference](docs/configuration.md) | Complete `.guardrails.toml` schema, config layer precedence and deep merge, and every supported environment variable |
| [CLI Reference](docs/cli-reference.md) | All 9 console entrypoints, `eng-check` stages and subcommands, `python -m` utilities, exit codes, and `.agent_check/` artifacts |
| [Quality Gates & Stack Adapters](docs/quality-gates-and-stacks.md) | Staged runner, gate profiles, Python stack (AST impact, combined `diff-cover`, Tier-1 branch floors, `mutmut`, `lint-tests`, redundancy audit), TypeScript Playwright shards, and writing a new `StackAdapter` |
| [FinOps Forensics & Story Lifecycle](docs/finops-and-story-lifecycle.md) | End-to-end story lifecycle (`preflight` to 0-token TLR), `eng-finops` and `agent_token_report.py`, `model-catalog.toml`, KV-cache cliffs, read-discipline KPIs, and multi-session attribution |
| [IDE, Skills, Plugin & BMAD v7.3.0 Integration](docs/ide-and-bmad-integration.md) | Keeping consumer repos agnostic, `eng-sync` workflow and `.gitignore` guards, bundled `skills/`, Antigravity `plugin/`, and BMAD v7.3.0 override templates |

## CLI Entrypoints

| Command | Purpose |
| --- | --- |
| `eng-check` | Staged check and deterministic gate runner (`static`, `impact`, `full`, `all`, `fuzz`, `budget`, `gate`, `e2e-shards`, `preflight`) plus subcommands (`run`, `search`, `stage-diff`, `fixer-guard`, `close-story`, `phase0`, `fmt-check`, `fmt-fix`, `sync-ide`) |
| `eng-search` | Bounded regex/literal repository search with built-in noise exclusions and `.rgignore` support |
| `eng-scout` | Deterministic zero-token Phase 0 AST/GitNexus scout pack generator |
| `eng-finops` | Single-command FinOps forensic audit bundle (WtU, KV-cache cliffs, compliance, attribution) |
| `eng-lint-tests` | Anti-bloat, anti-padding, quarantine, and security test linter (`--strict` default or `--ratchet`) |
| `eng-tlr` | Deterministic zero-token Tech Lead Report generator |
| `eng-mutmut` | Fail-closed ephemeral `mutmut` mutation gate and sequential `--batch` runner |
| `eng-export-context` | Deterministic Markdown export of a Git commit's diff and full touched file contents |
| `eng-sync` | Local IDE skills and BMAD v7.3.0 override materializer with fail-closed `.gitignore` guard |

## Minimal `.guardrails.toml`

Place `.guardrails.toml` at your target repository root:

```toml
stack = "python-ts"
diff_cover_min = 80
tier1_branch_min = 80.0
max_story_files = 15
unit_test_budget_s = 1.0

diff_excludes = [
  "packages/api-client/src/generated/**",
  "pnpm-lock.yaml",
  "uv.lock",
  "apps/web/dist/**",
]

[workspace]
python_pkg_roots = ["apps/api/src", "packages/core/src"]
python_src_roots = ["apps/api/src", "packages/core/src"]
e2e_dir = "apps/web/e2e"

[tier1_domain_specs]
auth_iam = ["my_app/routers/auth.py", "my_app/permissions/rbac.py"]

[closure]
tlr_dir = "_bmad-output/tech-lead-reports"
commit_tlr = false
```

See [`bmad-module/assets/eng-guardrails.example.toml`](bmad-module/assets/eng-guardrails.example.toml) for a commented starter template and [docs/configuration.md](docs/configuration.md) for the complete schema.

## Bundled Ecosystem & Governance

- [`skills/`](skills/) — Canonical skills directory (`bugfix`, `finops-audit`, `run-epic`, `export-commit-context`).
- [`plugin/README.md`](plugin/README.md) — Antigravity Plugin bundle (`plugin.json`, `rules/AGENTS.md`, `hooks.json`, `skills -> ../skills`).
- [`bmad-module/README.md`](bmad-module/README.md) — Thin BMAD v7.3.0 adapter module (`bmod.toml`, templates, CLI dispatcher).
- [`SECURITY.md`](SECURITY.md) — Supported versions and vulnerability reporting policy.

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
