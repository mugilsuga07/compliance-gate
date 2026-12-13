import json
import shutil

import pytest

from gate.decide import decide_all
from gate.docs import update_docs
from gate.evaluate import evaluate
from gate.extract import extract_all
from gate.hours import estimate
from gate.settings import ROOT


def test_hours_formula(project):
    h = estimate(project.root / "config" / "hours.yaml")
    assert h.hours_saved == pytest.approx((h.checking + h.emails - h.review) / 60)


def test_only_the_marked_blocks_change(project, con):
    shutil.copy(ROOT / "README.md", project.root)
    pager = project.root / "docs" / "one_pager.md"
    pager.write_text(pager.read_text().replace("## The problem", "## My own heading"))
    extract_all(project, con)
    decide_all(project, con)
    evaluate(project, con)
    assert update_docs(project) == ["README.md", "docs/one_pager.md"]
    first = pager.read_text()
    assert "## My own heading" in first and "20 of 20" in first and "mock mode" in first
    path = project.outputs / "eval_report.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "decisions_correct": 19}))
    update_docs(project)
    assert "19 of 20" in pager.read_text() and "| Decisions correct | 20 of 20" not in pager.read_text()


def test_committed_docs_have_their_results_filled_in():
    for name in ("README.md", "docs/one_pager.md"):
        text = (ROOT / name).read_text()
        assert "<!-- results:start -->\n|" in text and "<!-- hours:start -->\n|" in text
