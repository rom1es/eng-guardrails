# FinOps Forensics & Story Lifecycle

`eng-guardrails` treats AI coding tokens as a measurable engineering budget. Every story follows a deterministic, bounded-output lifecycle from scope preflight through a zero-token Tech Lead Report (TLR), backed by reproducible transcript forensics.

## End-to-End Story Lifecycle

```mermaid
flowchart LR
    P["preflight / phase0"] --> S["eng-scout (0 tokens)"]
    S --> I["Implement (eng-search, fmt-fix, impact)"]
    I --> G["gate --profile post-worker"]
    G --> D["stage-diff (+ signatures)"]
    D --> R["Review Lenses"]
    R --> F{"Fixes needed?"}
    F -- Yes --> FG["fixer-guard --check (exit 2 halts)"]
    FG --> I
    F -- No --> C["close-story (fail-fast)"]
    C --> T["eng-tlr (0-token TLR)"]
```

### 1. Scope Preflight (`eng-check preflight`)

Validates story/plan Markdown before implementation starts:

- Extracts backtick and bare repo-relative paths (expanding `{a,b}` brace groups) and fails if non-new required paths are missing on disk.
- Excludes `diff_excludes` paths from scope estimation and merges optional `--impact-json` and `--impact-files`.
- Enforces `max_story_files` (default `15`) unless `--allow-oversize --reason "..."` is passed.
- Estimates plan tokens (`(len(trimmed_chars) + 3) // 4`, excluding `## Review Triage Log`); warns above `1,600` tokens (target `<= 1,300` tokens).
- For `*-plan.md` files, validates YAML frontmatter `plan_conv_id` (required), optional `exec_conv_ids`, and `### AD-17 Test Delta` rows (`>= 4` columns).

### 2. Synchronous Phase 0 (`eng-check phase0` / `eng-scout`)

Runs preflight, GitNexus/AST blast radius, scout pack generation, and optional BMAD `tickets.py find` lookup in one synchronous process:

- `core/gitnexus_client.py` queries `GITNEXUS_API_URL` (`unix:`, `tcp://`, or `http://`) with a hard `500 ms` budget and falls back fail-open to local AST edges plus a dirty-file overlay.
- Writes `.agent_check/tmp/scout_pack-<story_id>.md` containing target symbol slices and line ranges, `> 200 L` bounded-read hints, Tier-1 risk hints, 1-hop caller/callee blast radius, existing test estate inventory, and matching capability/fixture table rows.

### 3. Implementation & Targeted Checks

During edits, keep token usage bounded:

- Search via `eng-search --pattern "<regex>" --path <dir>` (never raw `grep`/`rg`).
- Fix formatting and lint once with `eng-check fmt-fix <touched_files>`.
- Verify with `eng-check fmt-check <touched_files>` (`ruff format`, `ruff check`, `mypy --strict`, `<= 400 L` production cap).
- Run `eng-check impact --files <touched_files>` instead of full suites.

### 4. Independent Post-Worker Gate

```bash
eng-check gate --profile post-worker --auto-format --story-id <story_id>
```

Writes `.agent_check/gate_verdict.json` independently of agent self-reports and checks `fixer-guard` caps when `--story-id` is supplied.

### 5. Filtered Diff & Signature Staging (`eng-check stage-diff`)

```bash
eng-check stage-diff --base <baseline_revision>
```

Produces two workspace-local artifacts under `.agent_check/tmp/` (readable by sandboxed research subagents):

- `diff-<short_sha>.diff`: unified diff including untracked files, filtered by `diff_excludes` (and `planning_artifact_excludes` unless `--include-planning-artifacts` is set).
- `diff-<short_sha>-signatures.md`: changed Python/TypeScript symbol slices plus 1-hop caller/callee interface signatures from GitNexus/AST.

### 6. Stateful Fixer Guard (`eng-check fixer-guard`)

Tracks per-story retry counters atomically in `.agent_check/state/<story_id>.json` with hard caps:

- `MAX_FIXER_CALLS = 3`
- `MAX_CONSECUTIVE_FAILURES = 2`

Transitions:

```bash
eng-check fixer-guard --story <id> --check
eng-check fixer-guard --story <id> --record-dispatch --reason "patch review finding"
eng-check fixer-guard --story <id> --record-outcome --success
eng-check fixer-guard --story <id> --record-outcome --failure --reason "gate failed"
eng-check fixer-guard --story <id> --reset --operator-ack --reason "operator reset"
```

Breaching either cap causes `--check` to emit `HALT_OPERATOR_REQUIRED` and exit `2`. Calling `--reset` without `--operator-ack` also exits `2`.

### 7. Deterministic Story Closure (`eng-check close-story`)

Validates preconditions before executing any command:

- Plan exists and frontmatter `status` is `"built"` or `"done"`.
- `baseline_revision` is present and not `"NO_VCS"`.
- `exec_conv_ids` / `--conv` are present when a transcripts directory exists.
- Rejects shared `run_workflow` orchestrator UUIDs (from `ENG_GUARDRAILS_ORCHESTRATOR_CONV_ID` or detected `run_workflow` tool calls).
- Validates `### AD-17 Test Delta` schema.

Executes sequentially (fail-fast): `8` base steps plus dynamic fast prechecks and any declarative `[[closure.post_tlr_steps]]` (typically 11 steps in full-stack repos):

1. `ruff-check`
2. `ruff-format`
3. *(dynamic fast prechecks)*: `mypy --strict` on touched files and `ts-typecheck:<pkg>` for impacted TS packages
4. `pre-merge-fast`: `gate --profile pre-merge --skip-coverage`
5. `budget`: raw wall-time and per-unit-test caps
6. `full`: coupled coverage bundle (skips cleanly if a matching receipt exists; auto-forces `--no-skip` on active bounce state or missing `coverage.xml`)
7. `pre-merge`: full gate reusing `pre-merge-fast` verdict (runs coverage recovery if Python changed and `coverage.xml` is missing/empty)
8. `token-report`: writes `.agent_check/token_report.json`
9. `generate-tlr`: renders TLR with `--sync-index` and auto-attaches `.agent_check/tmp/mutmut-results-<story_id>.json` when present
10. *(declarative)*: each step from `[[closure.post_tlr_steps]]` (skipping entries whose `required_path` is absent)

### 8. Zero-Token Tech Lead Report (`eng-tlr`)

`eng_guardrails.core.generate_story_tlr` assembles the final Markdown report with zero LLM calls from plan frontmatter, gate verdict JSON, git lineage (`baseline_revision..HEAD`), scout pack, optional `mutmut` results, triage fallback JSON, token telemetry, and `AGENTS.md` / always-on rule byte counts. Supports `--check` for drift detection in CI.

---

## FinOps Forensics & Token Telemetry

`eng-finops` (`core/agent_finops_audit.py`) and `python -m eng_guardrails.core.agent_token_report` analyze agent JSONL transcripts deterministically.

### Weighted Cost Units (WtU)

Cost is normalized so `1.0 WtU = 1 fresh quick input token`:

$$\text{WtU} = (\text{fresh} + \text{cached} \times 0.10 + \text{output} \times 4.0) \times \text{tier\_multiplier}$$

Default tier multipliers (overridable via `--cost-config <json>`):

| Tier | Default Multiplier | Alias |
| --- | ---: | --- |
| `router` | `0.5` | — |
| `quick` | `1.0` | `flash` |
| `standard` | `1.5` | — |
| `deep` | `3.0` | `pro` |
| `unknown` | `1.0` | — |

### Model Catalog Resolution (`core/model_catalog.py`)

`resolve_model_catalog_path()` checks, in order:

1. Explicit catalog path argument
2. `ENG_GUARDRAILS_MODEL_CATALOG` environment variable
3. `[finops].model_catalog_path` in `.guardrails.toml`
4. `.agents/skills/bmad/assets/model-catalog.toml`
5. Built-in `FALLBACK_MODEL_CATALOG`

Models are matched by whole alphanumeric tokens (longest token set first). Any model containing the token `xhigh` is promoted to the `deep` tier. Unknown namespaces or unrecognized IDs classify as `"unknown"` (`1.0x`).

### KV-Cache Cliffs & Trigger Categories

A turn is flagged as a KV-cache cliff when `fresh_input >= 25,000` (`KV_CLIFF_FRESH_MIN`) and `cache_hit_rate <= 0.20` (`KV_CLIFF_MAX_HIT_RATE`). Excess WtU equals the extra cost paid for fresh tokens versus cached hits (`fresh * (1.0 - cached_input_weight) * tier_multiplier`).

Forensic attribution classifies each cliff into one of six triggers:

- `model_switch_plan_review` — switched model (higher tier or after plan review)
- `model_switch_plan_to_exec` — switched model (lower tier or after `exit_plan_mode`)
- `post_exit_plan_mode_prefix` — cold miss within 2 turns after `exit_plan_mode`
- `idle_ttl_expiry` — idle gap `>= 300s` between turns
- `async_task_wakeup_cold_miss` — cold miss after an async background task wakeup
- `other_cold_miss` — unclassified cold miss

### Read-Discipline & Session Hygiene KPIs

| Metric | Meaning |
| --- | --- |
| `duplicate_read_rate` | Repeated `read_file` calls / total `read_file` calls (default cap `0.05` / `5%`) |
| `post_edit_reread_count` | Confirmatory re-reads performed immediately after editing the same file |
| `cross_conversation_reread_count` | Files re-read redundantly across separate conversations in the same run |
| `generated_full_read_count` | Full reads of generated files, `openapi.json`, `pnpm-lock.yaml`, or `uv.lock` |
| `r_read_02_full_read_count` | Full reads of restricted large/archive/generated paths |
| `shell_and_chain_count` | Commands containing ` && ` chains instead of separate calls |
| `raw_grep_or_rg_count` | Raw `grep`/`egrep`/`fgrep`/`rg` shell invocations instead of `eng-search` |
| `edit_file_failure_count` | Failed `edit_file` calls indicating stale context or bad slices |
| `step_index_inversions` | Out-of-order step indices indicating split-brain transcripts |
| `reused_worker_session_count` | Worker sessions reused across multiple tasks |
| `root_peak_context_tokens` | Maximum context size in root conversations (target `<= 180k`, hard cap `220k`) |
| `max_subagent_peak_context_tokens` | Maximum context size across child subagents |
| `post_close_tail_wtu` | WtU spent on housekeeping turns after `close-story` |

All compliance thresholds are configurable under `[finops]` in `.guardrails.toml` (see [docs/configuration.md](configuration.md)).

### Multi-Session & Epic Attribution

- **Per-story attribution:** Store `plan_conv_id` and optional `exec_conv_ids` in `*-plan.md` YAML frontmatter. `eng-finops` and `close-story` automatically discover child subagent transcripts and `run_workflow` children.
- **Orchestrator exclusion:** Never pass a shared epic `run_workflow` orchestrator UUID into per-story `close-story --conv`. Audit the orchestrator once at epic level:
  ```bash
  eng-finops --conv <orchestrator_uuid> --stories-count <N> --git-range <base>..<head> --format markdown
  ```
- **Worktree & project discovery:** Use `--current-worktree`, `--project-name <name>`, `--project-id <uuid>`, or `--list-projects` against `conversation_summaries.db`. In `--current-worktree` and project audits, `ANTIGRAVITY_CONVERSATION_ID` is auto-excluded so the audit session never inflates its own totals.
- **Code churn efficiency:** Pass `--git-commit <sha>` or `--git-range <base>..<head>` to report `wtu_per_1k_loc`.
