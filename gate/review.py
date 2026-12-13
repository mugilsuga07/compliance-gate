"""What people do with the agent's decisions. Kept out of the app so it can be tested on its own."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from gate import db


class ReviewError(ValueError):
    """The action is not allowed. The message is written for the reviewer."""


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


def approve_payment(con: sqlite3.Connection, decision_id: int, actor: str, note: str = "") -> None:
    """Approve a READY or WARN pay app."""
    _record(con, decision_id, "approve_payment", actor, note)


def keep_on_hold(con: sqlite3.Connection, decision_id: int, actor: str, note: str = "") -> None:
    """Confirm that a pay app should not be paid yet, whatever the agent decided."""
    _record(con, decision_id, "keep_on_hold", actor, note)


def override_release(con: sqlite3.Connection, decision_id: int, actor: str, note: str) -> None:
    """Release a HOLD by hand. Always needs a written reason."""
    _record(con, decision_id, "override_release", actor, note)


def _record(con: sqlite3.Connection, decision_id: int, action: str, actor: str, note: str) -> None:
    """Check the action is allowed, then save it with an audit entry."""
    actor, note = _person(actor), note.strip()
    row = con.execute("SELECT * FROM decisions WHERE decision_id=?", (decision_id,)).fetchone()
    if row is None:
        raise ReviewError("That decision no longer exists. Refresh the page.")
    newest = con.execute("SELECT MAX(decision_id) FROM decisions WHERE payment_app_id=?",
                         (row["payment_app_id"],)).fetchone()[0]
    if newest != decision_id:
        raise ReviewError("The agent has checked this bill again since you opened it. Refresh and review the new result.")
    if action == "approve_payment" and row["decision"] == "HOLD":
        raise ReviewError("This bill is on hold. To pay it anyway, use 'Override and release' with a written reason.")
    if action == "override_release" and row["decision"] != "HOLD":
        raise ReviewError("This bill is not on hold, so there is nothing to override.")
    if action == "override_release" and not note:
        raise ReviewError("Write down why you are releasing this bill. A reason is required.")
    with con:
        con.execute("INSERT INTO approvals (decision_id, action, actor, note, acted_at) VALUES (?,?,?,?,?)",
                    (decision_id, action, actor, note or None, db.now()))
        db.audit(con, actor, action, "pay_apps", row["payment_app_id"],
                 {"decision_id": decision_id, "agent_decision": row["decision"], "note": note or None})


def save_draft(con: sqlite3.Connection, draft_id: int, subject: str, body: str, actor: str) -> None:
    """Save a person's edits to an email draft."""
    actor, row = _person(actor), _open_draft(con, draft_id)
    subject, body = " ".join(subject.split()), body.strip()
    if not subject or not body:
        raise ReviewError("An email needs both a subject and a message.")
    if (subject, body) == (row["subject"], row["body"].strip()):
        return
    with con:
        con.execute("UPDATE email_drafts SET subject=?, body=? WHERE draft_id=?", (subject, body + "\n", draft_id))
        db.audit(con, actor, "edit_email", "email_drafts", draft_id, {"vendor_id": row["vendor_id"]})


def review_draft(con: sqlite3.Connection, draft_id: int, approve: bool, actor: str) -> None:
    """Approve or reject an email draft. Approving changes its status only; nothing is sent."""
    actor, row = _person(actor), _open_draft(con, draft_id)
    status = "approved" if approve else "rejected"
    with con:
        con.execute("UPDATE email_drafts SET status=?, reviewed_by=?, reviewed_at=? WHERE draft_id=?",
                    (status, actor, db.now(), draft_id))
        db.audit(con, actor, f"{'approve' if approve else 'reject'}_email", "email_drafts", draft_id,
                 {"vendor_id": row["vendor_id"]})


def _open_draft(con: sqlite3.Connection, draft_id: int) -> sqlite3.Row:
    row = con.execute("SELECT * FROM email_drafts WHERE draft_id=?", (draft_id,)).fetchone()
    if row is None or row["status"] != "draft":
        raise ReviewError("This email has already been reviewed. Refresh the page.")
    return row


def _person(actor: str) -> str:
    """Approvals must carry a person's name, never the agent's."""
    actor = actor.strip()
    if not actor or actor.lower() == "agent":
        raise ReviewError("Enter your name in the sidebar first.")
    return actor
