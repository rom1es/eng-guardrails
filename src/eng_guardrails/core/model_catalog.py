"""Canonical model-tier classifier synced with `.agents/skills/bmad/assets/model-catalog.toml`."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MODEL_CATALOG_ENV_VAR = "ENG_GUARDRAILS_MODEL_CATALOG"
_DEFAULT_CATALOG_REL = Path(".agents") / "skills" / "bmad" / "assets" / "model-catalog.toml"
DEFAULT_MODEL_CATALOG_PATH = Path.cwd() / _DEFAULT_CATALOG_REL

CATALOG_TIERS: tuple[str, ...] = ("router", "quick", "standard", "deep")
TIER_ORDER: tuple[str, ...] = ("router", "quick", "standard", "deep", "unknown")
TIER_ALIASES: dict[str, str] = {"flash": "quick", "pro": "deep"}
BARE_TIER_SHORTHANDS: dict[str, str] = {
    "router": "router",
    "quick": "quick",
    "flash": "quick",
    "standard": "standard",
    "deep": "deep",
    "pro": "deep",
}
KNOWN_PUBLIC_NAMESPACES: frozenset[str] = frozenset(
    {
        "anthropic",
        "openai",
        "google",
        "gemini",
        "xai",
        "x-ai",
        "deepseek",
        "qwen",
        "alibaba",
        "moonshot",
        "moonshotai",
        "kimi",
        "glm",
        "zhipu",
        "z-ai",
        "zai",
        "minimax",
        "typesafe",
        "openrouter",
        "vertex",
        "bedrock",
        "azure",
    }
)

# Exact 1:1 mirror of `.agents/skills/bmad/assets/model-catalog.toml` for runtime fallback.
FALLBACK_MODEL_CATALOG: tuple[tuple[str, str], ...] = (
    ("gemini-decision", "router"),
    ("jev", "router"),
    ("claude-haiku", "quick"),
    ("claude-opus", "standard"),
    ("claude-sonnet", "standard"),
    ("claude-fable", "deep"),
    ("gpt-luna", "quick"),
    ("gpt-terra", "quick"),
    ("gpt-sol", "standard"),
    ("gpt-astra", "deep"),
    ("gpt-mini", "quick"),
    ("gpt-nano", "quick"),
    ("gemini-hydrogen", "quick"),
    ("gemini-helium", "quick"),
    ("gemini-argon", "quick"),
    ("gemini-flash", "quick"),
    ("gemini-neon", "standard"),
    ("gemini-carbon", "deep"),
    ("gemini-pro", "deep"),
    ("grok-non-reasoning", "quick"),
    ("grok-build", "quick"),
    ("grok", "standard"),
    ("grok-reasoning", "deep"),
    ("grok-multi-agent", "deep"),
    ("deepseek-flash", "quick"),
    ("deepseek-chat", "standard"),
    ("deepseek-pro", "deep"),
    ("deepseek-reasoner", "deep"),
    ("qwen-flash", "quick"),
    ("qwen-coder", "standard"),
    ("qwen-max", "deep"),
    ("qwen-thinking", "deep"),
    ("kimi-pro-highspeed", "quick"),
    ("kimi-highspeed", "quick"),
    ("kimi", "standard"),
    ("kimi-pro", "deep"),
    ("glm-flash", "quick"),
    ("glm-flashx", "quick"),
    ("glm", "standard"),
    ("minimax-flash", "quick"),
    ("minimax", "standard"),
)

_MODEL_TOKEN_RE = re.compile(r"[a-z]+|[0-9]+")


@dataclass(frozen=True, slots=True)
class CatalogModelEntry:
    """Single public model family entry from `model-catalog.toml`."""

    id: str
    tier: str
    tokens: frozenset[str]


def tokenize_model_id(text: str) -> frozenset[str]:
    """Extract lowercase alphanumeric tokens matching BMAD `detect_env.py` semantics."""
    return frozenset(_MODEL_TOKEN_RE.findall(text.lower()))


def _build_sorted_entries(pairs: list[tuple[str, str]]) -> tuple[CatalogModelEntry, ...]:
    built: list[CatalogModelEntry] = []
    for raw_id, raw_tier in pairs:
        model_id = raw_id.strip()
        tier = raw_tier.strip().lower()
        tokens = tokenize_model_id(model_id)
        if model_id and tier in CATALOG_TIERS and tokens:
            built.append(CatalogModelEntry(id=model_id, tier=tier, tokens=tokens))
    return tuple(sorted(built, key=lambda entry: len(entry.tokens), reverse=True))


def _merge_with_fallback(pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Append built-in fallback families missing from an implicit workspace catalog."""
    seen_tokens = {tokenize_model_id(mid) for mid, _ in pairs}
    return [
        *pairs,
        *(
            (fb_id, fb_tier)
            for fb_id, fb_tier in FALLBACK_MODEL_CATALOG
            if tokenize_model_id(fb_id) not in seen_tokens
        ),
    ]


def resolve_model_catalog_path(
    catalog_path: Path | None = None, *, repo_root: Path | None = None
) -> Path | None:
    """Resolve model catalog path from explicit arg, env var, `.guardrails.toml`, or default."""
    if catalog_path is not None:
        return catalog_path
    env_override = os.environ.get(MODEL_CATALOG_ENV_VAR, "").strip()
    if env_override:
        return Path(env_override).expanduser()
    if repo_root is not None:
        from eng_guardrails.core.guardrails_config import load_guardrails_config

        cfg_path = load_guardrails_config(repo_root).finops.model_catalog_path
        if cfg_path:
            p = Path(cfg_path)
            return p if p.is_absolute() else (repo_root / p)
        return repo_root / _DEFAULT_CATALOG_REL
    return Path.cwd() / _DEFAULT_CATALOG_REL


def load_model_catalog_entries(
    catalog_path: Path | None = None, *, repo_root: Path | None = None
) -> tuple[CatalogModelEntry, ...]:
    """Load catalog entries from TOML, falling back to `FALLBACK_MODEL_CATALOG`."""
    target = resolve_model_catalog_path(catalog_path, repo_root=repo_root)
    if target is not None and target.is_file():
        data: dict[str, Any] = tomllib.loads(target.read_text(encoding="utf-8"))
        raw_models = data.get("models")
        if isinstance(raw_models, list):
            pairs: list[tuple[str, str]] = []
            for item in raw_models:
                if not isinstance(item, dict):
                    continue
                model_id = str(item.get("id") or "").strip()
                tier = str(item.get("tier") or "").strip().lower()
                if model_id and tier in CATALOG_TIERS:
                    pairs.append((model_id, tier))
            if pairs:
                merged = pairs if catalog_path is not None else _merge_with_fallback(pairs)
                return _build_sorted_entries(merged)
    return _build_sorted_entries(list(FALLBACK_MODEL_CATALOG))


def classify_catalog_model(
    model_name: str,
    entries: tuple[CatalogModelEntry, ...] | None = None,
) -> str:
    """Classify a model string via BMAD catalog whole-token matching, or `'unknown'`."""
    cleaned = model_name.strip()
    if not cleaned:
        return "unknown"
    target = cleaned
    if "/" in cleaned:
        namespace, remainder = cleaned.split("/", 1)
        if namespace.strip().lower() not in KNOWN_PUBLIC_NAMESPACES:
            return "unknown"
        target = remainder
    bare = target.strip().lower()
    if bare in BARE_TIER_SHORTHANDS:
        return BARE_TIER_SHORTHANDS[bare]
    tokens = tokenize_model_id(target)
    if not tokens:
        return "unknown"
    catalog = entries if entries is not None else load_model_catalog_entries()
    for entry in catalog:
        if entry.tokens.issubset(tokens):
            return "deep" if "xhigh" in tokens else entry.tier
    return "unknown"
