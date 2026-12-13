"""Writes everything finance and subcontractors would see to outputs/. Nothing is ever sent."""
from __future__ import annotations

import csv
import html
import json
import sqlite3
from dataclasses import dataclass
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from gate import db
from gate.decide import load_facts
from gate.hours import estimate
from gate.messages import DOC_LABELS, FIELD_LABELS, how_to_fix, long_date, plural_days
from gate.parsing import format_cents, parse_cents, parse_date
from gate.review import approval_status
from gate.rules import DocumentFacts
from gate.settings import Settings

DECISIONS = ("READY", "WARN", "HOLD")
FILLS = {"READY": "C6E7CE", "WARN": "FFE699", "HOLD": "F4B6B6"}
MEANING = {"READY": "OK to pay", "WARN": "OK to pay, follow up", "HOLD": "Do not pay yet"}


@dataclass(frozen=True)
class Line:
    """One pay app with its latest decision, ready for reporting."""

    row: sqlite3.Row
    reasons: list[dict[str, Any]]
    cents: int
    expiry: date | None
    expiry_note: str
    review: str
    as_of: date

    @property
    def decision(self) -> str:
        return self.row["decision"]

    @property
    def days_left(self) -> int | None:
        return (self.expiry - self.as_of).days if self.expiry else None

    def document_status(self, doc_type: str) -> str:
        """'OK', or the problems found with one document."""
        found = [r["message"] for r in self.reasons if doc_type in r["documents"]]
        return " ".join(found) if found else "OK"


def load_lines(settings: Settings, con: sqlite3.Connection) -> list[Line]:
    """Every pay app with its latest decision."""
    minimum = settings.rules["extraction"]["min_confidence_for_decision"]
    lines = []
    for row in db.latest_decisions(con):
        expiry, note = earliest_expiry(load_facts(con, row["vendor_id"]).get("coi"), minimum)
        lines.append(Line(row, json.loads(row["reasons_json"]), parse_cents(row["amount_due_this_period"]) or 0,
                          expiry, note, approval_status(con, row["payment_app_id"]).label, settings.as_of))
    return lines


def earliest_expiry(facts: DocumentFacts | None, min_confidence: float) -> tuple[date | None, str]:
    """The first policy to run out, or why it is not known."""
    if facts is None:
        return None, "No certificate"
    dates = [parse_date(f.value) if f and f.confidence >= min_confidence else None
             for f in (facts.fields.get(n) for n in ("gl.exp", "auto.exp", "wc.exp"))]
    known = [d for d in dates if d]
    return (min(known), "") if len(known) == len(dates) else (None, "Not readable")


def build_all(settings: Settings, con: sqlite3.Connection) -> list[Path]:
    """Create every output file. Returns the paths written."""
    out = settings.outputs
    out.mkdir(exist_ok=True)
    lines = load_lines(settings, con)
    if not lines:
        raise ValueError("there are no decisions yet. Run 'make demo' first.")
    draft_emails(settings, con, lines)
    paths = [write_tracker(settings, con, lines), *write_eml_files(settings, con),
             *write_weekly_summary(settings, con, lines), write_teams_card(settings, lines)]
    db.audit(con, "agent", "write_reports", "outputs", details={"files": len(paths) + 1})
    con.commit()
    return [*paths, write_audit_csv(settings, con)]


def totals(lines: list[Line]) -> dict[str, tuple[int, int]]:
    """decision -> (count, cents)."""
    return {d: (sum(x.decision == d for x in lines), sum(x.cents for x in lines if x.decision == d))
            for d in DECISIONS}


def expiring(settings: Settings, lines: list[Line]) -> list[Line]:
    """Certificates that run out within the warning window, soonest first."""
    window = settings.rules["insurance"]["expiry"]["warn_if_expires_within_days"]
    return sorted((x for x in lines if x.days_left is not None and 0 <= x.days_left <= window),
                  key=lambda x: x.days_left or 0)


# ------------------------------------------------------------------ Excel tracker
def write_tracker(settings: Settings, con: sqlite3.Connection, lines: list[Line]) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    _table(ws, ["Decision", "Meaning", "Pay apps", "Amount due"],
           [[d, MEANING[d], n, cents / 100] for d, (n, cents) in totals(lines).items()]
           + [["Total", "", len(lines), sum(x.cents for x in lines) / 100]],
           widths=[14, 26, 12, 18], money=[4], decision_col=1)
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    ws.append([])
    ws.append([f"As of {long_date(settings.as_of)}. Rules version {settings.rules_version}. Fictional data."])

    _table(wb.create_sheet("Pay Apps"),
           ["Vendor", "Trade", "Pay app", "Amount due", "Decision", "Reasons", "Earliest insurance expiry",
            "Days left", "Insurance", "W-9", "Lien waiver", "Review"],
           [[x.row["vendor_name"], x.row["trade"], x.row["payment_app_id"], x.cents / 100, x.decision,
             "\n".join(r["message"] for r in x.reasons) or "All checks passed", x.expiry or x.expiry_note,
             x.days_left, x.document_status("coi"), x.document_status("w9"), x.document_status("lien_waiver"),
             x.review] for x in lines],
           widths=[30, 18, 22, 14, 11, 60, 16, 10, 34, 34, 34, 30], money=[4], dates=[7], decision_col=5)

    _table(wb.create_sheet("Expiring Soon"),
           ["Vendor", "Insurance expires", "Days left", "Insurance agent", "Amount due", "Decision"],
           [[x.row["vendor_name"], x.expiry, x.days_left, x.row["insurance_agent_email"], x.cents / 100, x.decision]
            for x in expiring(settings, lines)],
           widths=[30, 18, 10, 48, 14, 11], money=[5], dates=[2], decision_col=6)

    rows = []
    vendors = db.vendors(con)
    for doc in db.documents(con):
        run = db.latest_run(con, doc["document_id"])
        for f in db.run_fields(con, run["run_id"]) if run else []:
            rows.append([vendors[doc["vendor_id"]]["vendor_name"], DOC_LABELS[doc["doc_type"]],
                         FIELD_LABELS[f["field_name"]], f["value"] if f["value"] is not None else "(not read)",
                         f["confidence"], f["source_page"], f["source_text"]])
    _table(wb.create_sheet("Documents"),
           ["Vendor", "Document", "Field", "Value", "Confidence", "Page", "Words it was read from"], rows,
           widths=[30, 22, 36, 44, 12, 8, 50], percent=[5])
    path = settings.outputs / "tracker.xlsx"
    wb.save(path)
    return path


def _table(ws: Worksheet, header: list[str], rows: list[list[Any]], widths: list[int], money: list[int] = [],
           dates: list[int] = [], percent: list[int] = [], decision_col: int | None = None) -> None:
    """Write a formatted table with a frozen header, filters and decision colours."""
    for r, values in enumerate([header, *rows], start=1):
        for col, value in enumerate(values, start=1):
            cell = ws.cell(r, col, value)
            if isinstance(value, str):
                cell.data_type = "s"             # text read from a document must never run as a formula
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if r == 1:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="44546A")
            elif col in money:
                cell.number_format = "$#,##0.00"
            elif col in dates and isinstance(value, date):
                cell.number_format = "mmm d, yyyy"
            elif col in percent:
                cell.number_format = "0%"
            if r > 1 and col == decision_col and value in FILLS:
                cell.fill = PatternFill("solid", fgColor=FILLS[value])
                cell.font = Font(bold=True)
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}{len(rows) + 1}"


# ------------------------------------------------------------------ email drafts
def draft_emails(settings: Settings, con: sqlite3.Connection, lines: list[Line]) -> None:
    """Draft one email per vendor with something to fix.

    Re-running keeps a draft (with any edits or approval) while the vendor's problems are unchanged. When they
    change, the old unsent draft is retired and a new one is written. When the system failed to read a document,
    the vendor's email is left alone: that is our problem, and the full list of issues is not known yet.
    """
    for line in lines:
        reasons = line.reasons
        if any(r["code"] == "EXTRACTION_FAILED" for r in reasons):
            continue
        latest = con.execute("""SELECT e.*, d.reasons_json FROM email_drafts e JOIN decisions d USING (decision_id)
                                WHERE e.vendor_id=? ORDER BY e.draft_id DESC LIMIT 1""",
                             (line.row["vendor_id"],)).fetchone()
        previous = json.loads(latest["reasons_json"]) if latest else []
        superseded = latest is not None and latest["reviewed_by"] == "agent"
        if latest and previous == reasons and not superseded:
            continue
        if latest and latest["status"] in ("draft", "approved"):
            con.execute("UPDATE email_drafts SET status='rejected', reviewed_by='agent', reviewed_at=? WHERE draft_id=?",
                        (db.now(), latest["draft_id"]))
            db.audit(con, "agent", "retire_email_draft", "email_drafts", latest["draft_id"],
                     {"why": "the vendor's list of problems changed"})
        if not reasons:
            continue
        subject, body = compose_email(settings, line, reasons)
        cc = line.row["insurance_agent_email"] if any("coi" in r["documents"] for r in reasons) else None
        draft_id = con.execute(
            """INSERT INTO email_drafts (vendor_id, decision_id, to_addr, cc_addr, subject, body, created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (line.row["vendor_id"], line.row["decision_id"], line.row["contact_email"], cc, subject, body,
             db.now())).lastrowid
        db.audit(con, "agent", "draft_email", "email_drafts", draft_id,
                 {"vendor_id": line.row["vendor_id"], "reasons": [r["code"] for r in reasons]})


def compose_email(settings: Settings, line: Line, reasons: list[dict[str, Any]]) -> tuple[str, str]:
    """A short, friendly email that lists everything in one go."""
    month = f"{date.fromisoformat(line.row['billing_period_end']):%B}"
    project, company = line.row["project_name"], settings.rules["company"]["legal_name"]
    things = "one thing" if len(reasons) == 1 else f"{len(reasons)} things"
    if line.decision == "HOLD":
        subject = f"Action needed before your {month} payment – {project}"
        intro = (f"Thank you for your {month} bill of {format_cents(line.cents)} for {project}. Before we can release "
                 f"the payment, we need {things} from you:")
    else:
        subject = f"Please update your paperwork – {project}"
        intro = (f"Thank you for your {month} bill of {format_cents(line.cents)} for {project}. This isn't holding up "
                 f"your {month} payment, but we need {things} from you:")
    items = "\n\n".join(f"{i}. {how_to_fix(r['code'], r['detail'])}" for i, r in enumerate(reasons, start=1))
    body = (f"Hi {line.row['contact_name'].split()[0]},\n\n{intro}\n\n{items}\n\n"
            "Just reply to this email with the updated paperwork. If you have questions or think we've got something "
            f"wrong, let us know and we'll help.\n\nThank you,\nAccounts Payable\n{company}\n")
    return subject, body


def current_drafts(con: sqlite3.Connection) -> list[sqlite3.Row]:
    """The newest email per vendor, leaving out rejected ones."""
    return con.execute("""SELECT e.*, s.vendor_name FROM email_drafts e JOIN subcontractors s USING (vendor_id)
                          WHERE e.status != 'rejected' AND e.draft_id =
                                (SELECT MAX(draft_id) FROM email_drafts x WHERE x.vendor_id = e.vendor_id)
                          ORDER BY e.vendor_id""").fetchall()


def write_eml_files(settings: Settings, con: sqlite3.Connection) -> list[Path]:
    """One .eml per vendor, marked as an unsent draft."""
    folder = settings.outputs / "emails"
    folder.mkdir(exist_ok=True)
    for old in folder.glob("*.eml"):
        old.unlink()
    paths = []
    for d in current_drafts(con):
        msg = EmailMessage()
        msg["To"], msg["Subject"], msg["X-Unsent"] = d["to_addr"], d["subject"], "1"
        if d["cc_addr"]:
            msg["Cc"] = d["cc_addr"]
        msg.set_content(d["body"])
        path = folder / f"{d['vendor_id']}.eml"
        path.write_bytes(bytes(msg))
        paths.append(path)
    return paths


# ------------------------------------------------------------------ weekly summary and Teams card
def write_weekly_summary(settings: Settings, con: sqlite3.Connection, lines: list[Line]) -> list[Path]:
    """The same short summary as Markdown and as a web page."""
    count = totals(lines)
    sections: list[tuple[str, list[str], list[list[str]], str]] = []
    sections.append(("On hold: do not pay yet", ["Vendor", "Amount", "Why", "Review"],
                     [[x.row["vendor_name"], format_cents(x.cents), " ".join(r["message"] for r in x.reasons), x.review]
                      for x in sorted(lines, key=lambda x: -x.cents) if x.decision == "HOLD"], "Nothing is on hold."))
    sections.append(("OK to pay, but follow up", ["Vendor", "Amount", "What to follow up"],
                     [[x.row["vendor_name"], format_cents(x.cents), " ".join(r["message"] for r in x.reasons)]
                      for x in lines if x.decision == "WARN"], "No follow-ups."))
    window = settings.rules["insurance"]["expiry"]["warn_if_expires_within_days"]
    sections.append((f"Insurance expiring in the next {window} days", ["Vendor", "Expires", "Time left"],
                     [[x.row["vendor_name"], long_date(x.expiry), plural_days(x.days_left or 0)]
                      for x in expiring(settings, lines)], "None."))
    sections.append(("Emails waiting for your approval", ["Vendor", "To", "Subject"],
                     [[d["vendor_name"], d["to_addr"], d["subject"]] for d in current_drafts(con)
                      if d["status"] == "draft"], "None."))
    sections.append(("Estimated hours saved (based on assumptions)", ["Per month", "Hours"],
                     estimate(settings.root / "config" / "hours.yaml").rows(), ""))

    title = f"Subcontractor payments: week of {long_date(settings.as_of)}"
    n, cents = count["HOLD"]
    headline = (f"{format_cents(cents)} is on hold across {n} of {len(lines)} bills. "
                f"{format_cents(count['READY'][1] + count['WARN'][1])} is OK to pay once a person approves it.")
    note = "Fictional data. Nothing has been paid or sent."

    def md_row(cells: list[str]) -> str:
        return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"

    md = [f"# {title}", "", f"**{headline}**", "", md_row(["", "Bills", "Amount"]), "|---|---|---|"]
    md += [md_row([f"{d} ({MEANING[d].lower()})", str(k), format_cents(c)]) for d, (k, c) in count.items()]
    for heading, header, rows, empty in sections:
        md += ["", f"## {heading}", ""]
        md += [md_row(header), "|" + "---|" * len(header), *map(md_row, rows)] if rows else [empty]
    md += ["", f"_{note}_", ""]

    e = html.escape
    cards = "".join(f'<div class="card" style="background:#{FILLS[d]}"><b>{d}</b><span>{format_cents(c)}</span>'
                    f"<small>{k} bills · {MEANING[d]}</small></div>" for d, (k, c) in count.items())
    body = ""
    for heading, header, rows, empty in sections:
        body += f"<h2>{e(heading)}</h2>"
        body += ("<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in header) + "</tr>"
                 + "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in r) + "</tr>" for r in rows)
                 + "</table>") if rows else f"<p>{e(empty)}</p>"
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title><style>
body{{font:15px/1.5 -apple-system,"Segoe UI",Arial,sans-serif;color:#222;max-width:960px;margin:32px auto;padding:0 20px}}
h1{{font-size:24px;margin-bottom:4px}} h2{{font-size:17px;margin:28px 0 8px}} .lead{{font-size:17px}}
.cards{{display:flex;gap:12px;flex-wrap:wrap}} .card{{flex:1;min-width:180px;padding:14px;border-radius:6px}}
.card span{{display:block;font-size:22px}} table{{border-collapse:collapse;width:100%}}
th,td{{text-align:left;vertical-align:top;padding:7px 10px;border-bottom:1px solid #ddd}} th{{background:#f3f4f6}}
footer{{margin-top:28px;color:#666;font-size:13px}}</style></head><body>
<h1>{e(title)}</h1><p class="lead">{e(headline)}</p><div class="cards">{cards}</div>{body}
<footer>{e(note)}</footer></body></html>
"""
    paths = [settings.outputs / "weekly_summary.md", settings.outputs / "weekly_summary.html"]
    paths[0].write_text("\n".join(md))
    paths[1].write_text(page)
    return paths


def write_teams_card(settings: Settings, lines: list[Line]) -> Path:
    """A Microsoft Teams Adaptive Card payload. Simulated: it is saved, never posted."""
    count = totals(lines)
    card = {
        "type": "message",
        "attachments": [{
            "contentType": "application/vnd.microsoft.card.adaptive",
            "content": {
                "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
                "version": "1.4",
                "body": [
                    {"type": "TextBlock", "size": "Large", "weight": "Bolder", "wrap": True,
                     "text": f"{format_cents(count['HOLD'][1])} in subcontractor payments on hold"},
                    {"type": "TextBlock", "isSubtle": True, "wrap": True,
                     "text": f"As of {long_date(settings.as_of)}. Fictional data."},
                    {"type": "FactSet", "facts": [
                        {"title": d, "value": f"{n} bills, {format_cents(c)}"} for d, (n, c) in count.items()]},
                    {"type": "TextBlock", "wrap": True, "text": "Open the review app to approve or hold payments."},
                ]}}]}
    path = settings.outputs / "teams_alert.json"
    path.write_text(json.dumps(card, indent=2, ensure_ascii=False))
    return path


def write_audit_csv(settings: Settings, con: sqlite3.Connection) -> Path:
    """The full audit log as a spreadsheet-friendly file."""
    path = settings.outputs / "audit_log.csv"
    cursor = con.execute("SELECT * FROM audit_log ORDER BY log_id")
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([c[0] for c in cursor.description])
        writer.writerows(tuple(r) for r in cursor)
    return path
