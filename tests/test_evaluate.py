import pytest

from gate.decide import decide_all
from gate.evaluate import comparable, evaluate
from gate.extract import extract_all


@pytest.fixture
def decided(project, con):
    extract_all(project, con)
    decide_all(project, con)
    return project


def test_mock_run_is_perfect_and_says_it_is_mock(decided, con):
    r = evaluate(decided, con)
    assert (r["decisions_correct"], r["reasons_correct"], r["false_ready"]) == (20, 20, 0)
    assert r["field_mismatches"] == []
    assert "not meaningful in mock mode" in (decided.outputs / "eval_report.md").read_text()


def test_false_ready_is_detected(decided, con):
    con.execute("UPDATE decisions SET decision='READY', reasons_json='[]' WHERE payment_app_id LIKE '%S12%'")
    r = evaluate(decided, con)
    assert r["false_ready"] == 1 and "FALSE READY" in (decided.outputs / "eval_report.md").read_text()


def test_reading_a_smudged_value_counts_as_wrong(decided, con):
    con.execute("UPDATE extracted_fields SET value='03/03/2027' WHERE field_name='gl.exp' AND value IS NULL")
    r = evaluate(decided, con)
    assert [(m["field"], m["got"]) for m in r["field_mismatches"]] == [("gl.exp", "03/03/2027")]


def test_values_compare_after_normalising():
    assert comparable("gl.exp", "July 25, 2027") == comparable("gl.exp", "07/25/2027")
    assert comparable("amount", "$16,650.00") == comparable("amount", "16650.0")
    assert comparable("legal_name", "Acme, LLC") == comparable("legal_name", "ACME LLC")
    assert comparable("amount", "n/a") != comparable("amount", "0")
