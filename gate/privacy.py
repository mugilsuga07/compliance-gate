"""Keeps full tax IDs out of the database, cache, logs, screens and (where possible) AI requests."""
from __future__ import annotations

import re

# EIN 12-3456789, SSN 123-45-6789, or nine digits in a row, allowing for stray spaces from OCR
TIN_PATTERN = re.compile(r"(?<![\d-])(?:\d{2}\s?-\s?\d{7}|\d{3}\s?-\s?\d{2}\s?-\s?\d{4}|\d{9})(?![\d-])")


def mask_tins(text: str) -> str:
    """Replace any full tax ID with a masked version that keeps only the last four digits."""
    return TIN_PATTERN.sub(lambda m: "XX-XXX" + re.sub(r"\D", "", m.group())[-4:], text)


def last4(text: str) -> str | None:
    """The last four digits of whatever was read, or None if there are fewer than four."""
    digits = re.sub(r"\D", "", text)
    return digits[-4:] if len(digits) >= 4 else None
