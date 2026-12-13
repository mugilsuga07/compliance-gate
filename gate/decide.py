"""Applies the rules to every pay app and records the decisions."""
from __future__ import annotations

import json
import sqlite3
from collections import Counter

from gate import db
from gate.rules import DocumentFacts, FieldValue, check_pay_app, decide
from gate.settings import Settings


def load_facts(con: sqlite3.Connection, vendor_id: str) -> dict[str, DocumentFacts]:
    """The latest reading of each document a vendor has sent. A failed latest reading is never papered over."""
    facts: dict[str, DocumentFacts] = {}
    for doc in db.documents(con, vendor_id):
        run = db.latest_run(con, doc["document_id"])
        if run is None or run["status"] != "ok":
            facts[doc["doc_type"]] = DocumentFacts(failed=True)
            continue
        facts[doc["doc_type"]] = DocumentFacts({
            f["field_name"]: FieldValue(f["value"], f["confidence"] or 0.0) for f in db.run_fields(con, run["run_id"])})
    return facts


def decide_all(settings: Settings, con: sqlite3.Connection) -> Counter[str]:
    """Add one new decision per pay app. Earlier decisions are kept."""
    vendors = db.vendors(con)
    counts: Counter[str] = Counter()
    for pay_app in db.pay_apps(con):
        reasons = check_pay_app(pay_app, load_facts(con, pay_app["vendor_id"]), vendors[pay_app["vendor_id"]],
                                settings.rules, settings.as_of)
        decision = decide(reasons)
        decision_id = con.execute(
            "INSERT INTO decisions (payment_app_id, decision, reasons_json, rules_version, decided_at) VALUES (?,?,?,?,?)",
            (pay_app["payment_app_id"], decision, json.dumps([r.to_dict() for r in reasons]),
             settings.rules_version, db.now())).lastrowid
        db.audit(con, "agent", "decide", "pay_apps", pay_app["payment_app_id"],
                 {"decision_id": decision_id, "decision": decision, "reasons": [r.code for r in reasons],
                  "rules_version": settings.rules_version, "as_of": settings.as_of.isoformat()})
        counts[decision] += 1
    con.commit()
    return counts
