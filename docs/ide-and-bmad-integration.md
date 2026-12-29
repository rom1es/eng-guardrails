# IDE, Skills, Plugin & BMAD v7.3.0 Integration

`eng-guardrails` keeps consumer repositories 100% IDE- and methodology-agnostic. Instead of committing vendor-specific skill trees or BMAD override files into your project, commit only `.guardrails.toml` and materialize local tooling on demand with `eng-sync`.

## Recommended Consumer Repo `.gitignore`

```gitignore
.agents/
.claude/
.cursor/
_bmad/
.agent_check/
```

Only `.guardrails.toml` (and optional project scripts such as `scripts/lint_tests_ratchet.json` or `scripts/test_quarantine.json`) needs to be tracked in Git.

## `eng-sync` Local Materialization Workflow

`eng-sync` (also runnable as `eng-check sync-ide`) reads `.guardrails.toml`, copies bundled assets from the installed wheel (or repo checkout), renders parameterized BMAD overrides, and records every written path in `.agent_check/ide_sync_manifest.json`.

### Common Commands

```bash
# Sync canonical skills + project skill stubs for Antigravity (.agents/skills/)
eng-sync --ide antigravity

# Sync for Claude Code (.claude/skills/), Cursor (.cursor/skills/), or all three
eng-sync --ide claude
eng-sync --ide cursor
eng-sync --ide all

# Also copy bmod-eng-guardrails and render _bmad/custom/* overrides (BMAD v7.3.0)
eng-sync --ide antigravity --bmad

# Render overrides invoking eng-* via pinned uvx instead of PATH binaries
eng-sync --ide antigravity --bmad --cli-mode uvx

# Check for missing or drifted managed files (exit 1 on drift)
eng-sync --ide antigravity --bmad --check

# Remove ONLY files owned by .agent_check/ide_sync_manifest.json
eng-sync --clean
```

### Target Directory Mapping

| `--ide` Value | Destination Directory |
| --- | --- |
| `antigravity` *(default)* | `.agents/skills/` |
| `claude` | `.claude/skills/` |
| `cursor` | `.cursor/skills/` |
| `all` | All three directories above |

When `--bmad` is enabled:

- `bmod-eng-guardrails` (all module files except `templates/`) is copied into the first resolved IDE skill directory.
- Eight rendered files are written into `_bmad/custom/`:
  - `rules.toml`
  - `bmad-build.toml`
  - `bmad-build-auto.toml`
  - `bmad-agent-dev.toml`
  - `bmad-code-review.toml`
  - `bmad-review.toml`
  - `playbooks/GOVERNANCE-SSOT.md`
  - `playbooks/epic-run-workflow-template.md`
- Every generated TOML file is parsed and validated with `tomllib.loads()` before writing.
- If `_bmad/scripts/resolve_customization.py` is present in the target repo, `eng-sync` validates each override skill (`bmad-build`, `bmad-build-auto`, `bmad-agent-dev`, `bmad-code-review`, `bmad-review`) with `--check`.

### CLI Prefix Modes

- `--cli-mode path` *(default)*: uses bare `eng-*` commands, or `[ide].cli_prefix` if set in `.guardrails.toml`.
- `--cli-mode uvx`: prepends `uvx --from git+https://github.com/rom1es/eng-guardrails@v0.2.0`.
- `--cli-prefix "<prefix>"`: overrides both modes explicitly.

### Fail-Closed `.gitignore` Guard & Ownership Safety

- Before writing inside a Git repository, `eng-sync` runs `git check-ignore -q` on each target directory. If any target is **not** gitignored, `eng-sync` aborts with exit `1` and writes nothing. Pass `--allow-tracked` only if you intentionally commit generated files (emits a warning).
- Re-syncing compares against `.agent_check/ide_sync_manifest.json` and prunes stale files previously owned by `eng-sync`.
- `--clean` removes **only** manifest-owned files and empty parent directories. Upstream BMAD skills, `_bmad/config.toml`, and personal `*.user.toml` overrides are never touched.

### Declarative Project Skill Stubs (`[[ide.project_skills]]`)

Define repository-specific skills directly in `.guardrails.toml` without maintaining extra Markdown files in Git:

```toml
[[ide.project_skills]]
name = "design-system-sync"
description = "Sync design system tokens and prototypes."
doc_path = "docs/design-system/workflow.md"
commands = ["pnpm ds:check"]
```

`eng-sync` renders a clean `SKILL.md` stub for each entry inside every selected IDE skill directory.

---

## Bundled `skills/`

All skills live in a single canonical directory at [`skills/`](../skills/) (packaged into wheels as `eng_guardrails._bundled_skills`):

| Skill | Purpose |
| --- | --- |
| `bugfix` | Two-mode surgical bugfix protocol (Mode A bounded root-cause diagnosis + implementation; Mode B fresh-session closure for broad/sensitive fixes) |
| `finops-audit` | 3-turn read-only FinOps forensic audit workflow built around `eng-finops` and standardized report/prompt templates |
| `run-epic` | `run_workflow`-based multi-item epic orchestrator enforcing pre-closure rotation, item-scoped UUID attribution, tool hygiene, and fail-fast hotfix isolation |
| `export-commit-context` | Deterministic commit diff + full file export via `eng-export-context` / `eng_guardrails.core.export_commit_context` |

---

## Antigravity `plugin/`

The [`plugin/`](../plugin/) directory packages the repository as an Antigravity plugin:

- `plugin/plugin.json`: manifest (`name = "eng-guardrails"`, `version = "0.2.0"`, `suggestedPrompts`).
- `plugin/rules/AGENTS.md`: concise always-on agent rules emphasizing deterministic CLI checks, bounded search/reads, batched edits, and sequential verification.
- `plugin/hooks.json`: plugin hooks manifest (currently `{}`).
- `plugin/skills`: relative symlink to `../skills` so skill files have a single canonical source.

---

## BMAD v7.3.0 Adapter (`bmad-module/`)

[`bmad-module/`](../bmad-module/) is a thin BMAD v7.3.0 adapter module with zero duplicate skill copies:

- `bmod.toml`: declares `code = "eng-guardrails"`, `version = "0.2.0"`, `skills = []`, `required_skills = ["bmad-build"]`, and team config questions (`stack`, `diff_cover_min`, `max_story_files`, `unit_test_budget_s`).
- `scripts/eng_guardrails_cli.py`: dispatches 11 subcommands (`preflight`, `scout`, `gate`, `lint-tests`, `lint-rules`, `lint-governance`, `lint-spine`, `budget`, `stage-diff`, `token-report`, `generate-tlr`).
- `templates/*.tmpl`: parameterized TOML override and playbook templates rendered into `_bmad/custom/` by `eng-sync --bmad`.
- `assets/eng-guardrails.example.toml`: starter `.guardrails.toml` template.
- `assets/rules-generic.toml`: generic BMAD v7.3.0 cross-skill governance rules.
- `help/routing.toml`: intent-routing metadata for BMAD help discovery.

See [`bmad-module/README.md`](../bmad-module/README.md) for CLI dispatch fallback ordering and configuration precedence.
