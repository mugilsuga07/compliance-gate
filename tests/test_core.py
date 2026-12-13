import sqlite3

import pytest

from gate import db
from gate.names import normalise, same_project, similarity
from gate.pdf import read_pdf
from gate.privacy import TIN_PATTERN, mask_tins
from gate.settings import load_settings


def test_settings_load(project):
    assert project.rules["insurance"]["general_liability"]["each_occurrence_min"] == 1_000_000
    assert len(project.rules_version) == 12
    assert project.as_of.isoformat() == "2026-12-15"


def test_keys_never_appear_in_repr(project):
    s = load_settings(project.root, provider="openai", openai_api_key="sk-secret")
    assert "sk-secret" not in repr(s)


def test_unknown_provider_rejected(project):
    with pytest.raises(ValueError):
        load_settings(project.root, provider="nope")


def test_audit_is_append_only(con):
    db.audit(con, "tester", "did_thing", "thing", 1, {"a": 1})
    assert con.execute("SELECT actor FROM audit_log ORDER BY log_id DESC LIMIT 1").fetchone()[0] == "tester"
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        con.execute("UPDATE audit_log SET actor='x'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        con.execute("DELETE FROM audit_log")


def test_names():
    assert normalise("Volunteer St. Electric, LLC") == "volunteer st electric"
    assert similarity("Volunteer St. Electric, LLC", "Volunteer State Electric") == pytest.approx(0.93, abs=0.01)
    assert similarity("Cardinal Concrete Works, LLC", "Cardinal Concrete Works") == 1.0


def test_same_project():
    assert same_project("Fire Station 4 (Project X-1)", "Fire Station 4", "X-1")
    assert not same_project("Fire Station 5", "Fire Station 4", "X-1")
    assert not same_project("Fire Station 4 (Project X-2)", "Fire Station 4", "X-1")


def test_pdf_render_and_scan_detection(project, con):
    paths = {r["vendor_id"]: project.data / r["file_path"] for r in con.execute(
        "SELECT * FROM documents WHERE doc_type='coi'")}
    digital, scan = read_pdf(paths["V-S01"]), read_pdf(paths["V-S03"])
    assert digital.images[0].startswith(b"\x89PNG") and "CERTIFICATE" in digital.text
    assert scan.is_scan and not digital.is_scan


def test_tax_ids_are_masked(project, con):
    assert mask_tins("EIN 00-1234567") == "EIN XX-XXX4567"
    assert mask_tins("call 865-555-0100") == "call 865-555-0100"
    for row in con.execute("SELECT * FROM documents WHERE doc_type='w9'"):
        path = project.data / row["file_path"]
        assert TIN_PATTERN.search(read_pdf(path).text)
        assert not TIN_PATTERN.search(read_pdf(path, mask_tax_ids=True).text)
