"""Turns text as printed on a document into dates, cents and booleans. Returns None when it cannot."""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

DATE_FORMATS = ("%m/%d/%Y", "%B %d, %Y", "%b %d, %Y", "%Y-%m-%d")


def parse_date(text: str | None) -> date | None:
    """Accepts 11/30/2026, November 30, 2026, Nov 30, 2026 and 2026-11-30."""
    cleaned = " ".join((text or "").split())
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def parse_cents(text: str | float | int | None) -> int | None:
    """Money in whole cents: '$1,000,000' -> 100000000."""
    cleaned = re.sub(r"(?i)usd|[$,\s]", "", str(text if text is not None else ""))
    if not re.fullmatch(r"\d+(\.\d+)?", cleaned):
        return None
    try:
        return int((Decimal(cleaned) * 100).to_integral_value())
    except InvalidOperation:
        return None


def parse_bool(text: str | None) -> bool | None:
    return {"true": True, "false": False}.get((text or "").strip().lower())


def format_cents(cents: int) -> str:
    """100000 -> '$1,000.00'."""
    return f"${cents / 100:,.2f}"
