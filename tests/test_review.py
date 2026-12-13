import json
import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

from gate import db, review
from gate.decide import decide_all
from gate.extract import extract_all
from gate.report import build_all
from gate.settings import ROOT


@pytest.fixture
def ready(project, con):
    extract_all(project, con)
    decide_all(project, con)
    build_all(project, con)
    return project


def latest(con, sub):
    return next(r["decision_id"] for r in db.latest_decisions(con) if r["vendor_id"] == f"V-{sub}")


def status(con, sub):
    return review.approval_status(con, f"PA-HCG-2611-{sub}-11")


def test_approve_is_recorded_and_audited(ready, con):
    review.approve_payment(con, latest(con, "S01"), "Pat")
    assert status(con, "S01").payable
    entry = con.execute("SELECT * FROM audit_log ORDER BY log_id DESC LIMIT 1").fetchone()
    assert (entry["actor"], entry["action"]) == ("Pat", "approve_payment")


def test_hold_cannot_be_approved_and_override_needs_a_reason(ready, con):
    d = latest(con, "S20")
    with pytest.raises(review.ReviewError, match="on hold"):
        review.approve_payment(con, d, "Pat")
    with pytest.raises(review.ReviewError, match="reason is required"):
        review.override_release(con, d, "Pat", "   ")
    with pytest.raises(sqlite3.IntegrityError):                      # the database refuses it as well
        con.execute("INSERT INTO approvals (decision_id, action, actor, note, acted_at) VALUES (?,?,?,?,?)",
                    (d, "override_release", "Pat", " ", db.now()))
    con.rollback()
    assert not status(con, "S20").payable
    review.override_release(con, d, "Pat", "Renewal confirmed by phone")
    assert status(con, "S20").state == "overridden" and status(con, "S20").payable


def test_keep_on_hold_replaces_an_approval(ready, con):
    review.approve_payment(con, latest(con, "S01"), "Pat")
    review.keep_on_hold(con, latest(con, "S01"), "Pat")
    assert status(con, "S01").state == "kept_on_hold" and not status(con, "S01").payable


def test_agent_or_blank_name_cannot_approve(ready, con):
    for name in ("", "  ", "Agent"):
        with pytest.raises(review.ReviewError, match="your name"):
            review.approve_payment(con, latest(con, "S01"), name)


def test_stale_decision_cannot_be_approved(ready, con):
    old = latest(con, "S01")
    decide_all(ready, con)
    with pytest.raises(review.ReviewError, match="checked this bill again"):
        review.approve_payment(con, old, "Pat")


def change_field(con, sub, doc_type, field, value):
    con.execute("""UPDATE extracted_fields SET value=? WHERE field_name=? AND document_id=
                   (SELECT document_id FROM documents WHERE vendor_id=? AND doc_type=?)""",
                (value, field, f"V-{sub}", doc_type))


def test_approval_survives_an_unchanged_rerun_but_lapses_on_a_new_hold(ready, con):
    review.approve_payment(con, latest(con, "S01"), "Pat")
    decide_all(ready, con)
    assert status(con, "S01").payable
    change_field(con, "S01", "coi", "gl.exp", "12/01/2026")
    decide_all(ready, con)
    assert status(con, "S01").state == "lapsed" and not status(con, "S01").payable
    # Going back to READY does not quietly revive the old approval
    change_field(con, "S01", "coi", "gl.exp", "12/01/2027")
    decide_all(ready, con)
    assert status(con, "S01").state == "lapsed"


def test_override_covers_only_the_problems_the_reviewer_saw(ready, con):
    review.override_release(con, latest(con, "S17"), "Pat", "Agreed partial payment")
    decide_all(ready, con)
    assert status(con, "S17").payable
    change_field(con, "S17", "lien_waiver", "amount", "1.00")          # same kind of problem, different amount
    decide_all(ready, con)
    assert status(con, "S17").state == "lapsed"


def test_email_review(ready, con):
    ids = [r[0] for r in con.execute("SELECT draft_id FROM email_drafts ORDER BY draft_id LIMIT 2")]
    review.save_draft(con, ids[0], "New subject", "New body", "Pat")
    review.review_draft(con, ids[0], True, "Pat")
    review.review_draft(con, ids[1], False, "Pat")
    rows = con.execute("SELECT status, subject, reviewed_by FROM email_drafts ORDER BY draft_id LIMIT 2").fetchall()
    assert tuple(rows[0]) == ("approved", "New subject", "Pat") and rows[1]["status"] == "rejected"
    with pytest.raises(review.ReviewError, match="already been reviewed"):
        review.review_draft(con, ids[0], False, "Pat")


def test_app_pages_and_override_flow(ready, con, monkeypatch):
    monkeypatch.setenv("GATE_ROOT", str(ready.root))
    app = AppTest.from_file(str(ROOT / "app" / "app.py"), default_timeout=60).run()
    assert not app.exception and len(app.metric) == 3
    for page in ("Email drafts", "Audit log", "Bill details"):
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception, page
    app.selectbox[0].set_value("PA-HCG-2611-S20-11").run()
    press = lambda label: next(b for b in app.button if b.label == label).click().run()
    press("Override and release")
    assert any("reason is required" in e.value for e in app.error)
    app.main.text_input[0].set_value("Renewal confirmed by phone")      # form values are sent with the button press
    press("Override and release")
    assert not app.exception and status(con, "S20").payable
    assert json.loads(con.execute("SELECT details_json FROM audit_log ORDER BY log_id DESC LIMIT 1").fetchone()[0])[
        "note"] == "Renewal confirmed by phone"
