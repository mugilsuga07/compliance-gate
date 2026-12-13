"""Keeps the numbers in the write-ups in step with the latest evaluation.

Only the text between the <!-- name:start --> and <!-- name:end --> markers is replaced, so the rest of each
document can be edited freely.
"""
from __future__ import annotations

import json
import re
from typing import Any

from gate.hours import HoursEstimate, estimate
from gate.messages import DOC_LABELS
from gate.settings import Settings

DOCUMENTS = ("README.md", "docs/one_pager.md")


def results_block(r: dict[str, Any]) -> str:
    """The evaluation results as a short table."""
    rows = [["Decisions correct", f"{r['decisions_correct']} of {r['cases']}"],
            ["False READY (would have paid a bill that should be held)", str(r["false_ready"])],
            ["Exact list of reasons correct", f"{r['reasons_correct']} of {r['cases']}"]]
    if r["extraction_accuracy_meaningful"]:
        rows += [[f"Fields read correctly: {DOC_LABELS[d]}", f"{s['correct']} of {s['total']}"]
                 for d, s in r["fields"].items()]
        note = f"Latest run: {', '.join(r['models'])}, prompt {', '.join(r['prompt_versions'])}, fictional documents."
    else:
        note = ("Latest run: **mock mode**. This proves the rules, reports and app work. It says nothing about how well "
                "an AI model reads the documents; that needs a run with a real model.")
    return "\n".join(["| Result | Value |", "|---|---|", *(f"| {a} | {b} |" for a, b in rows), "", note])


def hours_block(h: HoursEstimate) -> str:
    """The hours-saved estimate as a table."""
    return "\n".join(["| Per month | Hours |", "|---|---|", *(f"| {a} | {b} |" for a, b in h.rows()), "",
                      "An estimate, not a measurement: every input is an assumption in `config/hours.yaml`."])


def update_docs(settings: Settings) -> list[str]:
    """Refresh the marked blocks. Returns the documents that contain them."""
    result = json.loads((settings.outputs / "eval_report.json").read_text())
    blocks = {"results": results_block(result), "hours": hours_block(estimate(settings.root / "config" / "hours.yaml"))}
    updated = []
    for name in DOCUMENTS:
        path = settings.root / name
        if not path.exists():
            continue
        before = text = path.read_text()
        for key, block in blocks.items():
            text = re.sub(rf"(<!-- {key}:start -->\n).*?(<!-- {key}:end -->)",
                          lambda m: f"{m.group(1)}{block}\n{m.group(2)}", text, flags=re.DOTALL)
        if text != before:
            path.write_text(text)
        updated.append(name)
    return updated
