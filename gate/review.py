"""What people do with the agent's decisions. Kept out of the app so it can be tested on its own."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class ApprovalStatus:
    """Where a pay app stands with the reviewers. Only payable=True may produce a bill."""

    state: str
    label: str
    payable: bool = False
    actor: str | None = None
    note: str | None = None


def approval_status(con: sqlite3.Connection, payment_app_id: str) -> ApprovalStatus:
    """The reviewers' latest action, checked against every decision made since.

    An approval lapses as soon as a later run puts the pay app on HOLD. An override lapses when a later run finds a
    HOLD reason the reviewer had not seen. A lapsed approval stays lapsed until a person decides again.
    """
    last = con.execute(
        """SELECT a.*, d.reasons_json FROM approvals a JOIN decisions d USING (decision_id)
           WHERE d.payment_app_id=? ORDER BY a.approval_id DESC LIMIT 1""", (payment_app_id,)).fetchone()
    if last is None:
        return ApprovalStatus("awaiting", "Awaiting review")
    who = {"actor": last["actor"], "note": last["note"]}
    if last["action"] == "keep_on_hold":
        return ApprovalStatus("kept_on_hold", f"Kept on hold by {last['actor']}", **who)

    accepted = hold_reasons(last["reasons_json"]) if last["action"] == "override_release" else set()
    later = con.execute("SELECT reasons_json FROM decisions WHERE payment_app_id=? AND decision_id>?",
                        (payment_app_id, last["decision_id"])).fetchall()
    if any(hold_reasons(d["reasons_json"]) - accepted for d in later):
        return ApprovalStatus("lapsed", f"Needs a new decision: new problems since {last['actor']} approved it", **who)
    if last["action"] == "override_release":
        return ApprovalStatus("overridden", f"Released by {last['actor']} despite hold", payable=True, **who)
    return ApprovalStatus("approved", f"Approved by {last['actor']}", payable=True, **who)


def hold_reasons(reasons_json: str) -> set[tuple[str, str]]:
    """The HOLD findings in a decision, including their specifics, so a changed amount counts as new."""
    return {(r["code"], r["message"]) for r in json.loads(reasons_json) if r["severity"] == "HOLD"}
