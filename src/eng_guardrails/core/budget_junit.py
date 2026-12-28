"""JUnit XML parsing, slow-test filtering, and nodeid resolution for raw budget checks."""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from pathlib import Path

DEFAULT_MAX_UNIT_TEST_S = 1.0
TOOLING_UNIT_TEST_PREFIX = "tests.unit.tooling."


def _validate_positive_limit(raw_val: object, *, label: str) -> float:
    if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float, str)):
        raise ValueError(f"Invalid {label}={raw_val!r}: must be a positive finite number")
    try:
        val = float(raw_val)
    except ValueError as exc:
        raise ValueError(f"Invalid {label}={raw_val!r}: must be a positive finite number") from exc
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f"Invalid {label}={raw_val!r}: must be > 0 and finite")
    return val


def _is_tooling_unit_test(classname: str) -> bool:
    return classname == "tests.unit.tooling" or classname.startswith(TOOLING_UNIT_TEST_PREFIX)


def resolve_junit_nodeid(repo_root: Path, test_id: str) -> str | None:
    """Resolve a JUnit `classname::name` ID to a repo-relative pytest nodeid when present."""
    if "::" not in test_id:
        return None
    classname, name = test_id.split("::", 1)
    classname = classname.strip()
    name = name.strip()
    if not classname or not name:
        return None
    parts = [p for p in classname.split(".") if p]
    if not parts:
        return None
    root = repo_root.resolve()
    for i in range(len(parts), 0, -1):
        candidate = (root / Path(*parts[:i])).with_suffix(".py")
        if candidate.is_file():
            rel_py = candidate.relative_to(root).as_posix()
            return "::".join([rel_py, *parts[i:], name])
    return None


def collect_junit_test_ids(xml_path: Path) -> set[str]:
    """Return all `<testcase>` full IDs (`classname::name`) present in a JUnit XML file."""
    if not xml_path.is_file():
        return set()
    try:
        tree = ET.parse(xml_path)
    except ET.ParseError:
        return set()
    seen: set[str] = set()
    for testcase in tree.getroot().iter("testcase"):
        classname = testcase.attrib.get("classname", "").strip()
        name = testcase.attrib.get("name", "").strip()
        test_id = f"{classname}::{name}" if classname else name
        if test_id:
            seen.add(test_id)
    return seen


def parse_slow_unit_tests(
    xml_path: Path,
    *,
    max_duration_s: float = DEFAULT_MAX_UNIT_TEST_S,
    tooling_max_duration_s: float | None = None,
    allowlist: frozenset[str] = frozenset(),
) -> list[tuple[str, float]]:
    """Return sorted `(test_id, duration_s)` exceeding effective cap outside `allowlist`."""
    base_cap = _validate_positive_limit(max_duration_s, label="max_duration_s")
    effective_tooling_cap = (
        max(
            base_cap,
            _validate_positive_limit(tooling_max_duration_s, label="tooling_max_duration_s"),
        )
        if tooling_max_duration_s is not None
        else base_cap
    )
    if not xml_path.is_file():
        return []
    try:
        tree = ET.parse(xml_path)
    except ET.ParseError:
        return []

    slow: list[tuple[str, float]] = []
    for testcase in tree.getroot().iter("testcase"):
        classname = testcase.attrib.get("classname", "").strip()
        name = testcase.attrib.get("name", "").strip()
        test_id = f"{classname}::{name}" if classname else name
        base_name = name.split("[", 1)[0]
        base_id = f"{classname}::{base_name}" if classname else base_name
        if test_id in allowlist or base_id in allowlist:
            continue
        try:
            dur = float(testcase.attrib.get("time", "0") or 0.0)
        except ValueError:
            continue
        cap = effective_tooling_cap if _is_tooling_unit_test(classname) else base_cap
        if dur > cap:
            slow.append((test_id, dur))
    return sorted(slow, key=lambda item: (-item[1], item[0]))


def find_stale_allowlist_ids(
    xml_path: Path,
    *,
    allowlist: frozenset[str],
) -> list[str]:
    """Return sorted `allowlist` entries absent from JUnit XML `<testcase>` IDs."""
    if not allowlist or not xml_path.is_file():
        return []
    try:
        tree = ET.parse(xml_path)
    except ET.ParseError:
        return []

    seen_ids: set[str] = set()
    for testcase in tree.getroot().iter("testcase"):
        classname = testcase.attrib.get("classname", "").strip()
        name = testcase.attrib.get("name", "").strip()
        test_id = f"{classname}::{name}" if classname else name
        base_name = name.split("[", 1)[0]
        base_id = f"{classname}::{base_name}" if classname else base_name
        seen_ids.add(test_id)
        seen_ids.add(base_id)
    return sorted(entry for entry in allowlist if entry not in seen_ids)
