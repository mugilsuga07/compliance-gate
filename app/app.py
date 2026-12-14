"""Review app: a person approves every payment and every email. Run with: make app"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import streamlit as st

from gate import db, review
from gate.messages import DOC_LABELS, FIELD_LABELS
from gate.parsing import format_cents
from gate.pdf import PdfContent, read_pdf
from gate.report import MEANING, Line, current_drafts, load_lines, totals, write_eml_files
from gate.settings import ROOT, Settings, load_settings

DEMO_SNAPSHOT = ROOT / "data" / "demo_snapshot.sqlite"       # saved results of the real OpenAI run

# Solid decision colours: background, text
SOLID = {"READY": ("#1b7f4b", "#fff"), "WARN": ("#ffc933", "#1c1b19"), "HOLD": ("#c8202f", "#fff")}
STYLE = "<style>.stMainBlockContainer{padding-top:2.6rem;max-width:1240px}h1{padding-top:0}" + "".join(
    f".st-key-total-{d} [data-testid=stMetric],.st-key-verdict-{d}{{background:{bg};border:0;border-radius:10px}}"
    f".st-key-total-{d} [data-testid=stMetric] *,.st-key-verdict-{d} *{{color:{fg}}}"
    f".st-key-total-{d} [data-testid=stMetricDelta]>div,.st-key-total-{d} [data-testid=stMetricDelta]{{background:none;padding:0}}"
    f".st-key-total-{d} [data-testid=stMetricValue]{{font-weight:700}}"
    f".st-key-verdict-{d}{{padding:18px 22px;gap:.3rem}}" for d, (bg, fg) in SOLID.items()) + "</style>"


def safe(text: str) -> str:
    """Show text literally: document text must not be treated as formatting."""
    return "".join(f"\\{ch}" if ch in r"\`*_{}[]()<>#+-.!|$~:" else ch for ch in text)


def finish(message: str) -> None:
    """Show a confirmation after the page reloads."""
    st.session_state["flash"] = message
    st.rerun()


def demo_connection() -> sqlite3.Connection:
    """A private in-memory copy of the saved results, so online visitors never see or change each other's work."""
    if "demo_con" not in st.session_state:
        # Streamlit runs each click on a new thread, but only one at a time per visitor
        con = sqlite3.connect(":memory:", check_same_thread=False)
        source = db.connect(DEMO_SNAPSHOT)
        source.backup(con)
        source.close()
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        st.session_state["demo_con"] = con
    return st.session_state["demo_con"]


@st.cache_data(show_spinner="Opening document…")
def page_images(path: str, sha256: str, doc_type: str) -> PdfContent:
    """Page images, with any tax ID masked. sha256 is only there to refresh the cache when the file changes."""
    return read_pdf(Path(path), dpi=110, mask_tax_ids=doc_type == "w9")


def dashboard(lines: list[Line]) -> None:
    st.title("Payments this month")
    columns = st.columns(3)
    for column, (decision, (count, cents)) in zip(columns, totals(lines).items()):
        with column.container(key=f"total-{decision}"):
            st.metric(f"{decision}: {MEANING[decision].lower()}", format_cents(cents), f"{count} bills",
                      delta_color="off", delta_arrow="off", border=True)

    left, right = st.columns(2)
    chosen = left.multiselect("Decision", list(MEANING), placeholder="All decisions")
    search = right.text_input("Vendor", placeholder="Search by name")
    shown = [x for x in lines if (not chosen or x.decision in chosen)
             and search.lower() in x.row["vendor_name"].lower()]
    if not shown:
        st.info("No bills match these filters.")
        return
    table = pd.DataFrame([{
        "Vendor": x.row["vendor_name"], "Trade": x.row["trade"], "Amount due": x.cents / 100, "Decision": x.decision,
        "Review": x.review, "Why": " ".join(r["message"] for r in x.reasons) or "All checks passed"} for x in shown])
    st.dataframe(table.style.map(lambda v: f"background-color: {SOLID[v][0]}; color: {SOLID[v][1]}; font-weight: 700", subset=["Decision"]),
                 hide_index=True, width="stretch", height=min(740, 38 + 35 * len(shown)),
                 column_config={"Amount due": st.column_config.NumberColumn(format="dollar"),
                                "Why": st.column_config.TextColumn(width="large")})
    st.caption("Open a bill under 'Bill details' to see the evidence and approve or hold it.")


def bill_details(settings: Settings, con, lines: list[Line], reviewer: str) -> None:
    st.title("Bill details")
    by_id = {x.row["payment_app_id"]: x for x in lines}
    chosen = st.selectbox("Bill", list(by_id), format_func=lambda i: (
        f"{by_id[i].row['vendor_name']}: {format_cents(by_id[i].cents)} ({by_id[i].decision})"))
    line = by_id[chosen]
    status = review.approval_status(con, chosen)

    with st.container(key=f"verdict-{line.decision}"):
        st.subheader(safe(f"{line.decision}: {MEANING[line.decision].lower()}"), anchor=False)
        st.markdown(f"**{safe(line.row['vendor_name'])}** · {safe(format_cents(line.cents))} due · {safe(status.label)}")
    if status.note:
        st.caption(f"Note: {safe(status.note)}")
    for r in line.reasons:
        (st.error if r["severity"] == "HOLD" else st.warning)(safe(r["message"]))
    if not line.reasons:
        st.success("All checks passed.")

    payment_actions(con, line, reviewer)
    st.divider()
    received = {d["doc_type"]: d for d in db.documents(con, line.row["vendor_id"])}
    for tab, doc_type in zip(st.tabs([DOC_LABELS[d][0].upper() + DOC_LABELS[d][1:] for d in DOC_LABELS]), DOC_LABELS):
        with tab:
            if doc_type in received:
                show_document(settings, con, received[doc_type])
            else:
                st.info(f"No {DOC_LABELS[doc_type]} has been received.")


def payment_actions(con, line: Line, reviewer: str) -> None:
    """Approve, hold or override. The rules about what is allowed live in gate/review.py."""
    on_hold = line.decision == "HOLD"
    with st.form(f"actions-{line.row['decision_id']}", border=True):
        note = st.text_input("Reason for releasing this bill (required to override)" if on_hold else "Note (optional)")
        left, right, _ = st.columns([2, 2, 3])
        release = left.form_submit_button("Override and release" if on_hold else "Approve payment",
                                          type="secondary" if on_hold else "primary", width="stretch")
        hold = right.form_submit_button("Keep on hold", type="primary" if on_hold else "secondary", width="stretch")
    if not (release or hold):
        return
    action, done = ((review.keep_on_hold, "Kept on hold.") if hold else
                    (review.override_release, "Released, with your reason recorded.") if on_hold else
                    (review.approve_payment, "Payment approved."))
    try:
        action(con, line.row["decision_id"], reviewer, note)
    except review.ReviewError as exc:
        st.error(str(exc))
    else:
        finish(done)


def show_document(settings: Settings, con, doc) -> None:
    """The page as received, beside what the AI read from it."""
    left, right = st.columns([2, 3])
    with left:
        path = settings.data / doc["file_path"]
        try:
            content = page_images(str(path), doc["sha256"], doc["doc_type"])
        except Exception:
            st.error("This file could not be opened.")
        else:
            if doc["doc_type"] == "w9" and content.is_scan:
                st.info("This W-9 is a scan, so its tax ID can't be masked automatically. Open the original file to see it.")
            else:
                for image in content.images:
                    st.image(image, width="stretch")
    with right:
        run = db.latest_run(con, doc["document_id"])
        if run is None or run["status"] != "ok":
            st.error("The AI could not read this document." + (f" ({safe(run['error'])})" if run and run["error"] else ""))
            return
        minimum = settings.rules["extraction"]["min_confidence_for_decision"]
        table = pd.DataFrame([{
            "Field": FIELD_LABELS[f["field_name"]],
            "Value": f["value"] if f["value"] is not None else "(not read)",
            "Confidence": f["confidence"], "Read from": f"p. {f['source_page'] or '?'}: {f['source_text']}" if f["source_text"] else ""}
            for f in db.run_fields(con, run["run_id"])])

        def highlight(row: pd.Series) -> list[str]:
            return ["background-color: #FFE699; color: #222" if row["Confidence"] < minimum else ""] * len(row)

        st.dataframe(table.style.apply(highlight, axis=1), hide_index=True, width="stretch",
                     height=38 + 35 * len(table),
                     column_config={"Value": st.column_config.TextColumn(width="medium"),
                                    "Confidence": st.column_config.ProgressColumn(
                                        format="percent", min_value=0, max_value=1, width="small")})
        st.caption(f"Read by: {run['model']}. Highlighted rows are below {minimum:.0%} confidence, so a person "
                   "should check them.")


def email_drafts(settings: Settings, con, reviewer: str, demo: bool) -> None:
    st.title("Email drafts")
    st.caption("Approving marks an email as ready. Nothing is ever sent from this app.")
    drafts = current_drafts(con)
    waiting = [d for d in drafts if d["status"] == "draft"]
    st.write(f"{len(waiting)} waiting for review, {len(drafts) - len(waiting)} approved.")
    for d in drafts:
        label = f"{d['vendor_name']}{' (approved)' if d['status'] == 'approved' else ''}"
        with st.expander(safe(label), expanded=bool(waiting) and d["draft_id"] == waiting[0]["draft_id"]):
            st.text(f"To: {d['to_addr']}" + (f"\nCc: {d['cc_addr']}" if d["cc_addr"] else ""))
            if d["status"] != "draft":
                st.text(f"Subject: {d['subject']}\n\n{d['body']}")
                st.caption(f"Approved by {safe(d['reviewed_by'])}")
                continue
            with st.form(f"draft-{d['draft_id']}", border=False):
                subject = st.text_input("Subject", d["subject"])
                body = st.text_area("Message", d["body"], height=320)
                a, b, c, _ = st.columns([1, 1, 1, 2])
                approve = a.form_submit_button("Approve", type="primary", width="stretch")
                save = b.form_submit_button("Save edits", width="stretch")
                reject = c.form_submit_button("Reject", width="stretch")
            if approve or save or reject:
                try:
                    if not reject:
                        review.save_draft(con, d["draft_id"], subject, body, reviewer)
                    if not save:
                        review.review_draft(con, d["draft_id"], approve, reviewer)
                except review.ReviewError as exc:
                    st.error(str(exc))
                else:
                    if not demo:
                        settings.outputs.mkdir(exist_ok=True)
                        write_eml_files(settings, con)
                    finish("Email approved. It has not been sent." if approve else
                           "Edits saved." if save else "Email rejected.")


def audit_log(con) -> None:
    st.title("Audit log")
    st.caption("Everything the agent and reviewers did, newest first. Entries can't be changed or deleted.")
    rows = con.execute("SELECT * FROM audit_log ORDER BY log_id DESC").fetchall()
    people_only = st.toggle("Show only actions by people")
    st.dataframe(pd.DataFrame([{
        "Time (UTC)": r["at"].replace("T", " ")[:19], "Who": r["actor"], "Action": r["action"].replace("_", " "),
        "Item": f"{r['entity']} {r['entity_id'] or ''}".strip(),
        "Details": ", ".join(f"{k}: {v}" for k, v in json.loads(r["details_json"] or "{}").items() if v is not None)}
        for r in rows if not people_only or r["actor"] != "agent"],
        columns=["Time (UTC)", "Who", "Action", "Item", "Details"]), hide_index=True, width="stretch", height=640)


def main(demo: bool = False) -> None:
    """demo=True is the public version: saved results, no API key, and nothing written to disk."""
    st.set_page_config(page_title="Compliance Gate", layout="wide")
    st.html(STYLE)
    settings = load_settings(Path(os.environ.get("GATE_ROOT", ROOT)))
    try:
        con = demo_connection() if demo else db.connect(settings.db_path)
        lines = load_lines(settings, con)
    except FileNotFoundError:
        lines = []
    if not lines:
        st.info("There is nothing to review yet. Run 'make demo' first, then refresh this page.")
        return
    with st.sidebar:
        st.subheader("Compliance Gate")
        page = st.radio("Go to", ["Dashboard", "Bill details", "Email drafts", "Audit log"], label_visibility="collapsed")
        reviewer = st.text_input("Your name", "Finance reviewer")
        st.caption(f"Payment date: {settings.as_of:%b %d, %Y}. Fictional data.")
    if demo:
        st.caption("Public demo: fictional data and saved results from a real AI run. Try anything. "
                   "Your changes are visible only to you and reset when you reload.")
    if flash := st.session_state.pop("flash", None):
        st.toast(flash)
    if page == "Dashboard":
        dashboard(lines)
    elif page == "Bill details":
        bill_details(settings, con, lines, reviewer)
    elif page == "Email drafts":
        email_drafts(settings, con, reviewer, demo)
    else:
        audit_log(con)
    if not demo:
        con.close()


if __name__ == "__main__":
    main()
