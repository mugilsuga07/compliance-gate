"""Compares company and project names."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

LEGAL_SUFFIXES = {"llc", "inc", "co", "corp", "corporation", "company", "ltd"}


def normalise(name: str) -> str:
    """Lowercase, letters only, without legal suffixes such as LLC or Inc."""
    return " ".join(t for t in re.sub(r"[^a-z]", " ", name.lower()).split() if t not in LEGAL_SUFFIXES)


def similarity(a: str, b: str) -> float:
    """How alike two company names are, from 0.0 to 1.0."""
    return SequenceMatcher(None, normalise(a), normalise(b)).ratio()


def same_project(printed: str, project_name: str, project_id: str) -> bool:
    """True when the printed project is this one.

    Digits are kept (Station 4 is not Station 5), and a printed "(Project X)" must match our project ID.
    """
    match = re.search(r"\(\s*project\s*:?\s*([^)]+)\)", printed, re.IGNORECASE)
    if match and _alnum(match.group(1)) != _alnum(project_id):
        return False
    bare = printed[:match.start()] + printed[match.end():] if match else printed
    return _alnum(bare) == _alnum(project_name)


def _alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())
