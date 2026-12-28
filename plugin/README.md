# `eng-guardrails` Antigravity Plugin

Bundles the canonical `skills/`, always-on rules (`rules/AGENTS.md`), and manifest (`plugin.json`) for Antigravity.

## Single Canonical Skills Directory

`plugin/skills` is a relative symlink to `../skills` so skill files are maintained in exactly one place across the package, Antigravity Plugin, and BMAD module adapter.
