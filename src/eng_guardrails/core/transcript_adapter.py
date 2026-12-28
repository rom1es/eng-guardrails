"""Optional transcript adapter isolating IDE-specific paths from FinOps core."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

DEFAULT_ANTIGRAVITY_BRAIN_REL = Path(".gemini") / "antigravity" / "brain"
DEFAULT_ANTIGRAVITY_DB_REL = Path(".gemini") / "antigravity" / "conversation_summaries.db"


class TranscriptAdapter(Protocol):
    """Protocol for optional IDE/agent transcript and metadata stores."""

    def transcripts_dir(self) -> Path | None:
        """Return the transcripts root directory when present, else `None`."""
        ...

    def summaries_db_path(self, tdir: Path | None = None) -> Path | None:
        """Return the read-only conversation summaries SQLite path when present, else `None`."""
        ...


class AntigravityTranscriptAdapter:
    """Optional adapter for local `~/.gemini/antigravity` transcripts and SQLite summaries."""

    def __init__(self, home: Path | None = None) -> None:
        """Initialize adapter anchored at `home` (defaults to `Path.home()`)."""
        self._home = home

    def _base_home(self) -> Path:
        return self._home if self._home is not None else Path.home()

    def transcripts_dir(self) -> Path | None:
        """Return `<home>/.gemini/antigravity/brain` when it exists as a directory."""
        cand = self._base_home() / DEFAULT_ANTIGRAVITY_BRAIN_REL
        return cand if cand.is_dir() else None

    def summaries_db_path(self, tdir: Path | None = None) -> Path | None:
        """Return `conversation_summaries.db` near `tdir` or under `~/.gemini/antigravity`."""
        candidates: list[Path] = []
        if tdir is not None:
            candidates.extend(
                [tdir / "conversation_summaries.db", tdir.parent / "conversation_summaries.db"]
            )
        candidates.append(self._base_home() / DEFAULT_ANTIGRAVITY_DB_REL)
        return next((c for c in candidates if c.is_file()), None)


class NullTranscriptAdapter:
    """No-op adapter for environments without local IDE transcript stores."""

    def transcripts_dir(self) -> Path | None:
        """Always return `None`."""
        return None

    def summaries_db_path(self, tdir: Path | None = None) -> Path | None:  # noqa: ARG002
        """Always return `None`."""
        return None
