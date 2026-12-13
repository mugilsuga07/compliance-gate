"""Estimates hours saved per month. Every input is an assumption from config/hours.yaml."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class HoursEstimate:
    """Monthly minutes for each kind of work."""

    checking: float
    emails: float
    review: float

    @property
    def hours_saved(self) -> float:
        return (self.checking + self.emails - self.review) / 60

    def rows(self) -> list[list[str]]:
        """Table rows: what, hours a month."""
        return [["Checking documents by hand", f"{self.checking / 60:.1f}"],
                ["Writing chase emails by hand", f"{self.emails / 60:.1f}"],
                ["Less: reviewing the agent's work", f"-{self.review / 60:.1f}"],
                ["Estimated hours saved", f"{self.hours_saved:.1f}"]]


def estimate(path: Path) -> HoursEstimate:
    """Work out the estimate from the assumptions file."""
    a = yaml.safe_load(path.read_text())
    return HoursEstimate(
        checking=a["manual_minutes_per_document_check"] * a["documents_per_month"],
        emails=a["manual_minutes_per_chase_email"] * a["emails_per_month"],
        review=a["review_minutes_per_pay_app"] * a["pay_apps_per_month"])
