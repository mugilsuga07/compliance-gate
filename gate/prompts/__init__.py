"""Versioned extraction prompts. Changing the wording means adding files for a new version."""
from __future__ import annotations

from pathlib import Path

PROMPT_VERSION = "v1"


def load_prompt(doc_type: str, version: str = PROMPT_VERSION) -> str:
    """The shared reading rules followed by the instructions for one document type."""
    folder = Path(__file__).parent
    return "\n\n".join((folder / f"{name}.{version}.md").read_text().strip() for name in ("common", doc_type))
