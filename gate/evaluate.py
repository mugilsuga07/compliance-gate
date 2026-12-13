"""Compares the latest run with the answer key: were the decisions right, and were the documents read correctly?"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from gate import db
from gate.messages import DOC_LABELS
from gate.names import normalise
from gate.parsing import parse_cents, parse_date
from gate.settings import Settings
from gate.truth import expected_fields, load_cases

DATE_FIELDS = {"gl.eff", "gl.exp", "auto.exp", "wc.exp", "signed_date", "through_date"}
MONEY_FIELDS = {"gl.each_occurrence", "gl.general_aggregate", "auto.combined_single_limit", "wc.el_each_accident",
                "amount"}
NAME_FIELDS = {"insured_name", "certificate_holder_name", "legal_name", "claimant", "customer"}


def comparable(field: str, value: str | None) -> Any:
    """Normalise a value so that '$1,000' and '1000.00' count as the same answer."""
    if value is None:
        return None
    if field in DATE_FIELDS:
        return parse_date(value) or f"unparsed: {value}"
    if field in MONEY_FIELDS:
        cents = parse_cents(value)
        return cents if cents is not None else f"unparsed: {value}"
    if field in NAME_FIELDS:
        return normalise(value)
    if field == "project_name":
        return normalise(value.split("(")[0])
    return value.strip().lower()


def evaluate(settings: Settings, con: sqlite3.Connection) -> dict[str, Any]:
    """Score the latest decisions and extractions, and write eval_report.json and eval_report.md."""
    cases = load_cases(settings.answer_key)
    decisions = {r["payment_app_id"]: r for r in db.latest_decisions(con)}
    if not decisions:
        raise ValueError("there are no decisions yet. Run 'make demo' first.")
    contractor = settings.rules["company"]["legal_name"]
    documents = {d["file_path"].removeprefix("documents/"): d for d in db.documents(con)}

    case_rows, mismatches, models = [], [], set()
    scores = {d: {"correct": 0, "total": 0} for d in DOC_LABELS}
    for case in cases:
        row = decisions[case["pay_app_id"]]
        got = sorted(r["code"] for r in json.loads(row["reasons_json"]))
        case_rows.append({
            "sub_id": case["sub_id"], "scenario": case["scenario"],
            "expected_decision": case["expected_decision"], "got_decision": row["decision"],
            "expected_reasons": sorted(case["expected_reasons"]), "got_reasons": got,
            "decision_correct": row["decision"] == case["expected_decision"],
            "reasons_correct": got == sorted(case["expected_reasons"]),
            "false_ready": case["expected_decision"] == "HOLD" and row["decision"] != "HOLD"})
        for doc_type, doc in case["documents"].items():
            if doc is None:
                continue
            received = documents.get(doc["file"])
            run = db.latest_run(con, received["document_id"]) if received else None
            fields = {f["field_name"]: f for f in db.run_fields(con, run["run_id"])} if run else {}
            if run:
                models.add((run["model"], run["prompt_version"]))
            for name, expected in expected_fields(doc_type, doc, contractor).items():
                found = fields.get(name)
                value = found["value"] if found else None
                # A missing reading is never counted as a correct "unreadable"
                correct = found is not None and comparable(name, value) == comparable(name, expected)
                scores[doc_type]["total"] += 1
                scores[doc_type]["correct"] += correct
                if not correct:
                    mismatches.append({"document": doc["file"], "field": name, "expected": expected, "got": value,
                                       "confidence": found["confidence"] if found else None,
                                       "note": "" if found else "document was not read"})

    result = {
        "provider": settings.provider, "models": sorted({m for m, _ in models}),
        "prompt_versions": sorted({p for _, p in models}), "as_of": settings.as_of.isoformat(),
        "rules_version": settings.rules_version, "cases": len(cases),
        "decisions_correct": sum(c["decision_correct"] for c in case_rows),
        "reasons_correct": sum(c["reasons_correct"] for c in case_rows),
        "false_ready": sum(c["false_ready"] for c in case_rows),
        "extraction_accuracy_meaningful": "mock" not in {m for m, _ in models},
        "fields": scores, "case_results": case_rows, "field_mismatches": mismatches}
    settings.outputs.mkdir(exist_ok=True)
    (settings.outputs / "eval_report.json").write_text(json.dumps(result, indent=2))
    (settings.outputs / "eval_report.md").write_text(to_markdown(result))
    db.audit(con, "agent", "evaluate", "outputs", details={
        k: result[k] for k in ("models", "prompt_versions", "decisions_correct", "reasons_correct", "false_ready")})
    con.commit()
    return result


def headline(r: dict[str, Any]) -> str:
    return f"{r['decisions_correct']}/{r['cases']} correct, {r['false_ready']} false READY"


def to_markdown(r: dict[str, Any]) -> str:
    """The evaluation as a readable report."""
    md = ["# Evaluation report", "", f"**{headline(r)}**", "",
          "A false READY is a bill the agent would let through that should have been held. It is the number that "
          "matters most.", "",
          f"- AI model: {', '.join(r['models'])} (prompt version {', '.join(r['prompt_versions'])})",
          f"- Payment date used: {r['as_of']}; rules version: {r['rules_version']}",
          f"- Exact list of reasons correct: {r['reasons_correct']}/{r['cases']}", ""]
    if not r["extraction_accuracy_meaningful"]:
        md += ["**Extraction accuracy is not meaningful in mock mode.** The mock provider returns the answer key, so "
               "this run tests the rules and reports, not the AI's reading.", ""]
    md += ["## Decisions", "", "| Sub | Scenario | Expected | Got | Expected reasons | Reasons found | Result |",
           "|---|---|---|---|---|---|---|"]
    for c in r["case_results"]:
        verdict = ("FALSE READY" if c["false_ready"] else "Wrong decision" if not c["decision_correct"]
                   else "Correct" if c["reasons_correct"] else "Reasons differ")
        md.append(f"| {c['sub_id']} | {c['scenario']} | {c['expected_decision']} | {c['got_decision']} | "
                  f"{', '.join(c['expected_reasons']) or '–'} | {', '.join(c['got_reasons']) or '–'} | {verdict} |")
    md += ["", "## Reading accuracy by document", "", "| Document | Fields correct | Accuracy |", "|---|---|---|"]
    for doc_type, s in r["fields"].items():
        md.append(f"| {DOC_LABELS[doc_type]} | {s['correct']}/{s['total']} | {s['correct'] / s['total']:.1%} |")
    md += ["", "## Fields that did not match", ""]
    if r["field_mismatches"]:
        md += ["| Document | Field | Expected | Got | Confidence |", "|---|---|---|---|---|"]
        for m in r["field_mismatches"]:
            confidence = "–" if m["confidence"] is None else f"{m['confidence']:.2f}"
            md.append(f"| {m['document']} | {m['field']} | {m['expected']} | {m['note'] or m['got']} | {confidence} |")
    else:
        md.append("None.")
    return "\n".join(md) + "\n"
