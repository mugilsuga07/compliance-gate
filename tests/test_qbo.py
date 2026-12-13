import json

import pytest

from gate import db, review
from gate.decide import decide_all
from gate.extract import extract_all
from gate.qbo import send_approved_bills


@pytest.fixture
def decided(project, con):
    extract_all(project, con)
    decide_all(project, con)
    return {r["vendor_id"][2:]: r["decision_id"] for r in db.latest_decisions(con)}


def bills(project):
    return {p.stem.split("-")[3] for p in (project.outputs / "qbo_mock").glob("*.json")}


def test_nothing_is_written_without_approval(project, con, decided):
    assert send_approved_bills(project, con) == []


def test_only_approved_or_overridden_pay_apps(project, con, decided):
    review.approve_payment(con, decided["S01"], "Pat")
    review.approve_payment(con, decided["S09"], "Pat")
    review.keep_on_hold(con, decided["S02"], "Pat")
    review.keep_on_hold(con, decided["S12"], "Pat")
    review.override_release(con, decided["S17"], "Pat", "Agreed partial payment")
    send_approved_bills(project, con)
    assert bills(project) == {"S01", "S09", "S17"}
    bill = json.loads((project.outputs / "qbo_mock" / "PA-HCG-2611-S17-11.json").read_text())["Bill"]
    assert bill["TotalAmt"] == 32400.0 and "Compliance: HOLD" in bill["PrivateNote"]
    assert "Agreed partial payment" in bill["PrivateNote"]
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action='write_mock_bill'").fetchone()[0] == 3


def test_lapsed_approval_produces_no_bill_and_removes_the_old_one(project, con, decided):
    review.approve_payment(con, decided["S01"], "Pat")
    send_approved_bills(project, con)
    assert bills(project) == {"S01"}
    con.execute("""UPDATE extracted_fields SET value='12/01/2026' WHERE field_name='gl.exp' AND document_id=
                   (SELECT document_id FROM documents WHERE vendor_id='V-S01' AND doc_type='coi')""")
    decide_all(project, con)
    assert send_approved_bills(project, con) == [] and bills(project) == set()
