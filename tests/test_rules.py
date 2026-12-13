import copy
import json
from datetime import date

import pytest

from gate.decide import decide_all
from gate.extract import extract_all
from gate.messages import TEXT, how_to_fix
from gate.rules import DocumentFacts, FieldValue, check_pay_app, decide
from gate.settings import load_settings

RULES = load_settings(provider="mock").rules
AS_OF = date(2026, 12, 15)
VENDOR = {"vendor_name": "Acme Paving"}
PAY_APP = {"project_name": "Town Hall", "project_id": "T-1", "billing_period_end": "2026-11-30",
           "amount_due_this_period": 1000.10}
GOOD = {
    "coi": {"insured_name": "Acme Paving, LLC", "certificate_holder_name": "Harborline Construction Group, Inc.",
            "gl.each_occurrence": "$1,000,000", "gl.general_aggregate": "$2,000,000", "gl.addl_insd": "true",
            "gl.eff": "06/01/2026", "gl.exp": "06/01/2027", "auto.combined_single_limit": "1000000",
            "auto.exp": "June 1, 2027", "wc.statutory": "true", "wc.el_each_accident": "500000",
            "wc.exp": "2027-06-01", "description_names_contractor_as_additional_insured": "true"},
    "w9": {"legal_name": "Acme Paving LLC", "tin_present": "true", "tin_last4": "1234", "signed": "true",
           "signed_date": "01/01/2026"},
    "lien_waiver": {"waiver_type": "conditional_progress", "claimant": "Acme Paving, LLC", "customer": "Harborline",
                    "project_name": "Town Hall (Project T-1)", "through_date": "11/30/2026", "amount": "$1,000.10",
                    "signed": "true"},
}


def run(changes=None, remove=None, failed=None, confidence=None, rules=RULES, as_of=AS_OF):
    values = copy.deepcopy(GOOD)
    for (doc, name), value in (changes or {}).items():
        values[doc][name] = value
    docs = {d: DocumentFacts({n: FieldValue(v, (confidence or {}).get((d, n), 0.95)) for n, v in fields.items()})
            for d, fields in values.items() if d != remove}
    if failed:
        docs[failed] = DocumentFacts(failed=True)
    return check_pay_app(PAY_APP, docs, VENDOR, rules, as_of)


def codes(**kwargs):
    return [(r.code, r.severity) for r in run(**kwargs)]


def test_clean_is_ready():
    assert run() == [] and decide([]) == "READY"


CASES = {
    ("COI_EXPIRED", "HOLD"): {("coi", "auto.exp"): "12/14/2026"},
    ("COI_EXPIRING_URGENT", "WARN"): {("coi", "wc.exp"): "12/22/2026"},
    ("COI_EXPIRING_SOON", "WARN"): {("coi", "gl.exp"): "01/14/2027"},
    ("GL_LIMIT_LOW", "HOLD"): {("coi", "gl.general_aggregate"): "$1,999,999"},
    ("AUTO_LIMIT_LOW", "HOLD"): {("coi", "auto.combined_single_limit"): "$500,000"},
    ("WC_MISSING", "HOLD"): {("coi", "wc.el_each_accident"): "$100,000"},
    ("ADDL_INSURED_MISSING", "HOLD"): {("coi", "gl.addl_insd"): "false",
                                       ("coi", "description_names_contractor_as_additional_insured"): "false"},
    ("CERT_HOLDER_WRONG", "HOLD"): {("coi", "certificate_holder_name"): "Somebody Else Builders"},
    ("CERT_HOLDER_NAME_CLOSE", "WARN"): {("coi", "certificate_holder_name"): "Harborlin Construction Group"},
    ("INSURED_NAME_MISMATCH", "HOLD"): {("coi", "insured_name"): "Zenith Roofing"},
    ("INSURED_NAME_CLOSE", "WARN"): {("coi", "insured_name"): "Acme Pavings"},
    ("W9_UNSIGNED", "HOLD"): {("w9", "signed"): "false"},
    ("W9_TIN_MISSING", "HOLD"): {("w9", "tin_present"): "false"},
    ("W9_NAME_MISMATCH", "WARN"): {("w9", "legal_name"): "Acme Pavings"},
    ("W9_NAME_DIFFERENT", "HOLD"): {("w9", "legal_name"): "Zenith Roofing"},
    ("WAIVER_UNSIGNED", "HOLD"): {("lien_waiver", "signed"): "false"},
    ("WAIVER_WRONG_TYPE", "HOLD"): {("lien_waiver", "waiver_type"): "unconditional_progress"},
    ("WAIVER_AMOUNT_MISMATCH", "HOLD"): {("lien_waiver", "amount"): "$1,000.12"},
    ("WAIVER_PERIOD_MISMATCH", "HOLD"): {("lien_waiver", "through_date"): "10/31/2026"},
    ("WAIVER_PROJECT_MISMATCH", "HOLD"): {("lien_waiver", "project_name"): "Library"},
    ("LOW_CONFIDENCE_FIELD", "HOLD"): {("coi", "gl.exp"): None},
}


@pytest.mark.parametrize("expected", CASES, ids=lambda e: e[0])
def test_each_rule(expected):
    assert codes(changes=CASES[expected]) == [expected]


@pytest.mark.parametrize("doc,code", [("coi", "COI_MISSING"), ("w9", "W9_MISSING"), ("lien_waiver", "WAIVER_MISSING")])
def test_missing_documents(doc, code):
    assert codes(remove=doc) == [(code, "HOLD")]


def test_extraction_failed():
    assert codes(failed="w9") == [("EXTRACTION_FAILED", "HOLD")]


def test_every_reason_code_is_tested_and_has_wording():
    tested = {c for c, _ in CASES} | {"COI_MISSING", "W9_MISSING", "WAIVER_MISSING", "EXTRACTION_FAILED"}
    assert tested == set(TEXT)
    for reason in [r for ch in CASES.values() for r in run(changes=ch)]:
        assert "{" not in reason.message + how_to_fix(reason.code, reason.detail)


def test_boundaries():
    for day, expected in (("12/15/2026", "COI_EXPIRING_URGENT"), ("12/22/2026", "COI_EXPIRING_URGENT"),
                          ("12/23/2026", "COI_EXPIRING_SOON"), ("01/14/2027", "COI_EXPIRING_SOON")):
        assert codes(changes={("coi", "gl.exp"): day}) == [(expected, "WARN")]
    assert codes(changes={("coi", "gl.exp"): "01/15/2027"}) == []
    assert codes(changes={("lien_waiver", "amount"): "$1,000.11"}) == []      # within the 1 cent tolerance


def test_low_confidence_blocks_dependent_rules():
    # The value says "expired" but the AI is unsure, so we hold for a person rather than claim it expired
    got = run(changes={("coi", "gl.exp"): "01/01/2020"}, confidence={("coi", "gl.exp"): 0.79})
    assert [r.code for r in got] == ["LOW_CONFIDENCE_FIELD"] and got[0].detail["fields"] == ["coi:gl.exp"]
    assert codes(confidence={("coi", "gl.exp"): 0.80}) == []


def test_unparseable_values_are_held_not_guessed():
    assert codes(changes={("lien_waiver", "amount"): "see attached"}) == [("LOW_CONFIDENCE_FIELD", "HOLD")]
    assert codes(changes={("coi", "gl.exp"): "02/30/2027"}) == [("LOW_CONFIDENCE_FIELD", "HOLD")]


def test_one_low_confidence_reason_lists_all_fields():
    got = run(changes={("coi", "gl.exp"): None, ("w9", "signed"): None, ("lien_waiver", "amount"): None})
    assert len(got) == 1 and len(got[0].detail["fields"]) == 3


def test_clear_problem_still_reported_beside_an_unreadable_field():
    got = codes(changes={("coi", "gl.exp"): None, ("coi", "auto.exp"): "12/01/2026"})
    assert got == [("COI_EXPIRED", "HOLD"), ("LOW_CONFIDENCE_FIELD", "HOLD")]


def test_additional_insured_box_missing_versus_unreadable():
    box, text = ("coi", "gl.addl_insd"), ("coi", "description_names_contractor_as_additional_insured")
    assert codes(changes={box: None}) == []                                            # description is enough
    assert codes(changes={box: None, text: "false"}) == [("ADDL_INSURED_MISSING", "HOLD")]
    assert codes(changes={box: None, text: "false"}, confidence={box: 0.2}) == [("LOW_CONFIDENCE_FIELD", "HOLD")]


def test_no_workers_comp_does_not_also_complain_about_its_dates():
    assert codes(changes={("coi", "wc.statutory"): "false", ("coi", "wc.exp"): None,
                          ("coi", "wc.el_each_accident"): None}) == [("WC_MISSING", "HOLD")]


def test_thresholds_come_from_the_rules_file():
    rules = copy.deepcopy(RULES)
    rules["insurance"]["general_liability"]["each_occurrence_min"] = 5_000_000
    assert codes(rules=rules) == [("GL_LIMIT_LOW", "HOLD")]


def test_full_mock_run_matches_answer_key_exactly(project, con):
    extract_all(project, con)
    decide_all(project, con)
    got = {r["payment_app_id"]: (r["decision"], sorted(x["code"] for x in json.loads(r["reasons_json"])))
           for r in con.execute("SELECT * FROM decisions")}
    cases = json.loads(project.answer_key.read_text())["cases"]
    assert got == {c["pay_app_id"]: (c["expected_decision"], sorted(c["expected_reasons"])) for c in cases}
