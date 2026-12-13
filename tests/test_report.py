import email
import json
from email import policy

import pytest
from openpyxl import load_workbook

from gate.decide import decide_all
from gate.extract import extract_all
from gate.privacy import TIN_PATTERN
from gate.report import build_all


@pytest.fixture
def reported(project, con):
    extract_all(project, con)
    decide_all(project, con)
    build_all(project, con)
    return project


def read_email(project, vendor):
    return email.message_from_bytes((project.outputs / "emails" / f"{vendor}.eml").read_bytes(), policy=policy.default)


def test_files_exist(reported):
    for name in ("tracker.xlsx", "weekly_summary.md", "weekly_summary.html", "teams_alert.json", "audit_log.csv"):
        assert (reported.outputs / name).stat().st_size > 0
    card = json.loads((reported.outputs / "teams_alert.json").read_text())
    assert card["attachments"][0]["content"]["type"] == "AdaptiveCard"


def test_tracker(reported):
    wb = load_workbook(reported.outputs / "tracker.xlsx")
    assert wb.sheetnames == ["Summary", "Pay Apps", "Expiring Soon", "Documents"]
    assert wb["Pay Apps"].max_row == 21 and wb["Pay Apps"].freeze_panes == "A2"
    assert [r[0].value for r in wb["Expiring Soon"].iter_rows(min_row=2)] == ["Pinecrest Mechanical", "Smoky Ridge Plumbing"]
    assert [c.value for c in wb["Summary"]["C"][1:5]] == [7, 3, 10, 20]


def test_thirteen_drafts_and_none_for_ready_vendors(reported, con):
    files = {p.stem for p in (reported.outputs / "emails").glob("*.eml")}
    ready = {r[0] for r in con.execute("""SELECT p.vendor_id FROM decisions JOIN pay_apps p USING (payment_app_id)
                                          WHERE decision='READY'""")}
    assert len(files) == 13 and len(ready) == 7 and not files & ready


def test_email_lists_both_problems_and_copies_the_agent(reported):
    msg = read_email(reported, "V-S20")
    body = msg.get_content()
    assert "2 things" in body and "insurance" in body and "lien waiver" in body
    assert msg["Cc"] and "Action needed before your November payment" in msg["Subject"]
    assert read_email(reported, "V-S17")["Cc"] is None
    assert "isn't holding up" in read_email(reported, "V-S09").get_content()


def test_no_output_contains_a_tax_id(reported):
    text = "".join(p.read_text() for p in reported.outputs.rglob("*") if p.is_file() and p.suffix != ".xlsx")
    text += " ".join(str(v) for ws in load_workbook(reported.outputs / "tracker.xlsx")
                     for row in ws.iter_rows(values_only=True) for v in row)
    assert not TIN_PATTERN.search(text)


def test_rerun_keeps_edited_drafts_and_replaces_changed_ones(reported, con):
    con.execute("UPDATE email_drafts SET body='edited by a person', status='approved' WHERE vendor_id='V-S20'")
    con.execute("UPDATE email_drafts SET status='rejected', reviewed_by='Pat' WHERE vendor_id='V-S12'")
    decide_all(reported, con)
    build_all(reported, con)
    assert con.execute("SELECT COUNT(*) FROM email_drafts").fetchone()[0] == 13
    assert "edited by a person" in read_email(reported, "V-S20").get_content()
    assert not (reported.outputs / "emails" / "V-S12.eml").exists()
    # A signed W-9 arrives for S16: its old draft is retired
    con.execute("""UPDATE extracted_fields SET value='true' WHERE field_name='signed' AND document_id=
                   (SELECT document_id FROM documents WHERE vendor_id='V-S16' AND doc_type='w9')""")
    decide_all(reported, con)
    build_all(reported, con)
    assert not (reported.outputs / "emails" / "V-S16.eml").exists()


def test_document_text_cannot_become_an_excel_formula(reported, con):
    con.execute("UPDATE extracted_fields SET value='=1+1' WHERE field_name='claimant'")
    build_all(reported, con)
    ws = load_workbook(reported.outputs / "tracker.xlsx")["Documents"]
    cells = [c for c in ws["D"] if c.value == "=1+1"]
    assert cells and all(c.data_type == "s" for c in cells)


def test_our_own_failure_does_not_email_the_vendor(project, con):
    extract_all(project, con)
    con.execute("""UPDATE extraction_runs SET status='error' WHERE document_id=
                   (SELECT document_id FROM documents WHERE vendor_id='V-S01' AND doc_type='coi')""")
    decide_all(project, con)
    build_all(project, con)
    assert not (project.outputs / "emails" / "V-S01.eml").exists()
