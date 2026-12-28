# FinOps Audit Report Template

Use this canonical structure for every FinOps audit so reports stay compact, comparable across runs, and reproducible at zero token overhead.

- **Length budget:** `<= 1,500` words (single conversation) / `<= 2,500` words (project or epic).
- **Source of truth:** Copy exact numbers directly from `eng-finops` output. Label any estimate explicitly as `Est.`.

---

```markdown
# FinOps Audit — <Target Label>

> **Scope:** `<conv_uuid(s) | project_name | epic>` (`<root>` root, `<subagents>` subagents, `<turns>` LLM turns)
> **Workspace DB:** `<workspace_project_id>` (`<N>` total convs in DB)
> **Reproduce:** `<exact eng-finops command>`
> **Self-Audit Footprint:** `<turns>` turns, `<peak>` peak context, `<wtu>` WtU (optional)

## 1. Executive Scorecard

| Metric | Observed | Configured Baseline | Status |
| :--- | ---: | ---: | :--- |
| **Total `WtU`** | `<value>` | — | `<INFO>` |
| **`WtU / story`** | `<value or N/A>` | `<baseline>` | `<PASS/FAIL/N/A>` |
| **`WtU / 1k LOC`** | `<value or N/A>` | — | `<INFO/N/A>` |
| **Cache Hit %** | `<value>%` | `> 90%` ideal | `<PASS/WARN>` |
| **`deep` (`3.0x`) share** | `<value>%` | `<baseline>` | `<PASS/FAIL>` |
| **`cliff_excess_wtu`** | `<value>` (`<count>` cliffs) | `0` target | `<PASS/WARN>` |
| **Root peak context** | `<value>` tokens | `<target>` (`<hard>` hard) | `<PASS/WARN/FAIL>` |

### Model Breakdown

| Model | Tier | Turns | Billed Input | Cache Hit | Output | WtU | Share |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `<model>` | `<tier>` | `<n>` | `<n>` | `<x.x>%` | `<n>` | `<n>` | `<x.x>%` |

## 2. Compliance Audit

Include the deterministic compliance rows emitted by `eng-finops`:

| Control | Target | Observed | Verdict |
| :--- | :--- | :--- | :--- |
| `<control>` | `<target>` | `<observed>` | **<PASS/WARN/FAIL/N/A>** |

## 3. Forensic Waste, KV-Cache Cliffs & Attribution Gap

### 3.1 Exact KV-Cache Cliff Triggers

| Conv | Step | Trigger Category | Model Transition | Fresh In | Hit % | Gap (s) | Excess WtU |
| :--- | ---: | :--- | :--- | ---: | ---: | ---: | ---: |
| `<short>` | `S<n>` | `<category>` | `<prev> -> <model>` | `<n>` | `<x.x>%` | `<s or ->` | `<n>` |

### 3.2 Lifecycle Churn, Tool Errors & Top Cost Turns

- **Lifecycle counts:** `<close_story, gate_post_worker, gate_pre_merge, fmt_check, fmt_fix, stage_diff, phase0, scout_pack>`
- **Review lenses detected:** `<list or none>`
- **Tool errors / wrong-flag retries:** `<error_tool_count>` total (`<wrong_flag_errors>` wrong-flag)
- **Multi-prompt scope creep / post-close tail:** `<multi_prompt_conversations>` convs, `<post_close_tail_wtu>` WtU tail
- **Verbose output turns (`>= 1,500` out):** `<short:step (n out)>`
- **Top cost turns:** `<top 3-5 turns with short id, step, model, WtU, tools>`

### 3.3 Report Attribution Gap

- **Matched Reports:** `<count and filenames>`
- **Committed Total:** `<attributed_wtu>` WtU
- **Actual Audited Total:** `<actual_wtu>` WtU
- **Attribution Gap:** **`<gap_wtu>` WtU (`<gap_pct>%`)** — `<reason>`

## 4. Ranked Actionable Findings & Optimization Potential

| Priority | Finding / Root Cause | Quantified WtU Impact | Target Lever (Tooling / Rule / Workflow) | Effort |
| :--- | :--- | ---: | :--- | :--- |
| **P0** | `<finding>` | `<Est. WtU / %>` | `<file or rule>` | `<Low/Med/High>` |
| **P1** | `<finding>` | `<Est. WtU / %>` | `<file or rule>` | `<Low/Med/High>` |
| **P2** | `<finding>` | `<Est. WtU / %>` | `<file or rule>` | `<Low/Med/High>` |

## 5. Fresh-Session Remediation Handoff

> Audit complete. **Do not implement fixes in this thread.** Open a fresh session and paste one of the scoped prompts below:

- **Remediation 1 (`P0`):** `<1-3 line copy-pasteable prompt naming exact file(s) and verification command>`
```
