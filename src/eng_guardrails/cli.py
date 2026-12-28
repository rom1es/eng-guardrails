"""Console script entrypoints for `eng-guardrails`."""

from __future__ import annotations

import sys


def eng_check(argv: list[str] | None = None) -> int:
    """Entrypoint for `eng-check`."""
    from eng_guardrails.core.agent_check import main

    return int(main(argv if argv is not None else sys.argv[1:]))


def eng_search(argv: list[str] | None = None) -> int:
    """Entrypoint for `eng-search`."""
    from eng_guardrails.core.agent_search import main

    return int(main(argv if argv is not None else sys.argv[1:]))


def eng_scout(argv: list[str] | None = None) -> int:
    """Entrypoint for `eng-scout`."""
    from eng_guardrails.core.scout_pack import main

    return int(main(argv if argv is not None else sys.argv[1:]))


def eng_finops(argv: list[str] | None = None) -> int:
    """Entrypoint for `eng-finops`."""
    from eng_guardrails.core.agent_finops_audit import main

    return int(main(argv if argv is not None else sys.argv[1:]))


def eng_lint_tests(argv: list[str] | None = None) -> int:
    """Entrypoint for `eng-lint-tests`."""
    from eng_guardrails.stacks.python.lint_tests import main

    return int(main(argv if argv is not None else sys.argv[1:]))


def eng_tlr(argv: list[str] | None = None) -> int:
    """Entrypoint for `eng-tlr`."""
    from eng_guardrails.core.generate_story_tlr import main

    return int(main(argv if argv is not None else sys.argv[1:]))
