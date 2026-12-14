"""The public demo: real saved results, private to each visitor, and nothing written to disk."""
import hashlib
import re

import pytest
from streamlit.testing.v1 import AppTest

from gate import db
from gate.privacy import TIN_PATTERN
from gate.settings import ROOT

SNAPSHOT = ROOT / "data" / "demo_snapshot.sqlite"


def open_demo() -> AppTest:
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=60).run()
    assert not app.exception and len(app.metric) == 3
    return app


def press(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def test_snapshot_is_the_untouched_real_run():
    tins = re.findall(r'"tin": "([^"]+)"', (ROOT / "data" / "answer_key.json").read_text())
    tins += [t.replace("-", "") for t in tins]
    assert tins
    con = db.connect(SNAPSHOT)
    assert {r["model"] for r in con.execute("SELECT model FROM extraction_runs")} == {"gpt-6-luna"}
    assert con.execute("SELECT COUNT(*) FROM approvals").fetchone()[0] == 0
    assert len(db.latest_decisions(con)) == 20
    for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        for row in con.execute(f"SELECT * FROM {table}"):
            for column in set(row.keys()) - {"sha256"}:          # a file fingerprint can hold nine digits in a row
                assert not TIN_PATTERN.search(str(row[column])) or isinstance(row[column], float), (table, column)
            assert not any(tin in str(value) for tin in tins for value in row), table
    con.close()


def test_visitors_are_isolated_and_nothing_is_saved(monkeypatch, tmp_path):
    def no_files(*args):
        pytest.fail("the demo must not write files")
    monkeypatch.setattr("gate.report.write_eml_files", no_files)
    monkeypatch.setattr("app.app.write_eml_files", no_files)
    before = hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest()
    first, second = open_demo(), open_demo()
    for app in (first, second):
        app.sidebar.radio[0].set_value("Bill details").run()
        app.selectbox[0].set_value("PA-HCG-2611-S20-11").run()
    first.main.text_input[0].set_value("Renewal confirmed by phone")
    press(first, "Override and release")
    second.run()
    assert any("despite hold" in m.value for m in first.markdown)
    assert not any("despite hold" in m.value for m in second.markdown)
    first.sidebar.radio[0].set_value("Email drafts").run()
    press(first, "Approve")
    assert hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest() == before
