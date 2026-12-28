"""Unit tests for scout symbol manifest generation for Python and TypeScript."""

from __future__ import annotations

from pathlib import Path

from eng_guardrails.core.scout_pack import build_scout_pack


def test_scout_pack_emits_compact_symbol_and_line_range_manifest_for_py_and_ts(
    tmp_path: Path,
) -> None:
    py_file = tmp_path / "scripts" / "sample_mod.py"
    py_file.parent.mkdir(parents=True, exist_ok=True)
    py_file.write_text(
        "class WidgetSvc:\n"
        "    def run(self) -> int:\n"
        "        return 1\n\n"
        "def helper_fn() -> str:\n"
        "    return 'ok'\n\n"
        "async def async_job() -> None:\n"
        "    return None\n",
        encoding="utf-8",
    )
    ts_file = tmp_path / "apps" / "web" / "src" / "widget.ts"
    ts_file.parent.mkdir(parents=True, exist_ok=True)
    ts_file.write_text(
        "export const LIMIT = 10;\n\n"
        "export function calcTotal(a: number): number {\n"
        "  return a + 1;\n"
        "}\n\n"
        "export interface WidgetProps {\n"
        "  id: string;\n"
        "}\n\n"
        "export const buildLabel = (name: string) => (\n"
        "  name.trim()\n"
        ");\n",
        encoding="utf-8",
    )

    pack = build_scout_pack(
        tmp_path, targets=["scripts/sample_mod.py", "apps/web/src/widget.ts"], queries=[]
    )
    assert "### Symbol & Line-Range Manifest" in pack
    assert "| Slice (`path:start-end`) | Symbol |" in pack
    for expected_row in (
        "| `scripts/sample_mod.py:1-3` | `class WidgetSvc` |",
        "| `scripts/sample_mod.py:2-3` | `WidgetSvc.run` |",
        "| `scripts/sample_mod.py:5-6` | `def helper_fn` |",
        "| `scripts/sample_mod.py:8-9` | `async def async_job` |",
        "| `apps/web/src/widget.ts:1-1` | `export LIMIT` |",
        "| `apps/web/src/widget.ts:3-5` | `export calcTotal` |",
        "| `apps/web/src/widget.ts:7-9` | `export WidgetProps` |",
        "| `apps/web/src/widget.ts:11-13` | `export buildLabel` |",
    ):
        assert expected_row in pack
