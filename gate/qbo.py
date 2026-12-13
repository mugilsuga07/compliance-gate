"""QuickBooks hand-off. Simulated: bills are written to files, never sent to QuickBooks.

A real sandbox adapter only needs to implement QboAdapter; nothing else would change.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Protocol

from gate import db
from gate.parsing import parse_cents
from gate.review import approval_status
from gate.settings import Settings


class QboAdapter(Protocol):
    """Anything that can receive an approved bill."""

    def create_bill(self, payment_app_id: str, vendor: dict[str, Any], bill: dict[str, Any]) -> str:
        """Deliver the bill and return a reference to it."""
        ...


class MockQboAdapter:
    """Writes what would be sent to QuickBooks into outputs/qbo_mock/."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.json"):            # a bill whose approval has lapsed must not linger
            old.unlink()

    def create_bill(self, payment_app_id: str, vendor: dict[str, Any], bill: dict[str, Any]) -> str:
        path = self._folder / f"{payment_app_id}.json"
        path.write_text(json.dumps({"simulated": True, "Vendor": vendor, "Bill": bill}, indent=2, ensure_ascii=False))
        return path.name


def send_approved_bills(settings: Settings, con: sqlite3.Connection, adapter: QboAdapter | None = None) -> list[str]:
    """Hand over every pay app a person has approved and whose approval still stands."""
    adapter = adapter or MockQboAdapter(settings.outputs / "qbo_mock")
    sent = []
    for row in db.latest_decisions(con):
        status = approval_status(con, row["payment_app_id"])
        if not status.payable:
            continue
        vendor, bill = build_bill(settings, row, status.note if status.state == "overridden" else None)
        reference = adapter.create_bill(row["payment_app_id"], vendor, bill)
        db.audit(con, "agent", "write_mock_bill", "pay_apps", row["payment_app_id"],
                 {"file": reference, "approved_by": status.actor, "approval": status.state})
        sent.append(row["payment_app_id"])
    con.commit()
    return sent


def build_bill(settings: Settings, row: sqlite3.Row, override_note: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """A vendor and a bill shaped like QuickBooks Online's."""
    amount = (parse_cents(row["amount_due_this_period"]) or 0) / 100
    memo = f"Compliance: {row['decision']} – {row['payment_app_id']}"
    if override_note:
        memo += f" (released by a person: {override_note})"
    vendor = {"DisplayName": row["vendor_name"], "PrimaryEmailAddr": {"Address": row["contact_email"]}}
    bill = {
        "VendorRef": {"value": row["vendor_id"], "name": row["vendor_name"]},
        "DocNumber": f"{row['vendor_id']}-{row['application_number']}",
        "TxnDate": settings.as_of.isoformat(),
        "DueDate": settings.as_of.isoformat(),          # assumption: due on the payment run date
        "CurrencyRef": {"value": "USD"},
        "TotalAmt": amount,
        "PrivateNote": memo,
        "Line": [{
            "Amount": amount, "DetailType": "AccountBasedExpenseLineDetail",
            "Description": f"{row['project_name']}, work through {row['billing_period_end']}",
            "AccountBasedExpenseLineDetail": {"AccountRef": {"name": "Subcontractors"}}}]}
    return vendor, bill
