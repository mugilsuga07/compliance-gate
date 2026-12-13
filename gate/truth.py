"""Maps the answer key onto the extracted field names.

Used only by the mock provider and the evaluation. The rules engine never sees it.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

NAMED_AS_INSURED = "included as additional insured"


def load_cases(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text())["cases"]


def expected_fields(doc_type: str, doc: dict[str, Any], contractor: str) -> dict[str, str | None]:
    """The correct stored value for every field of one document (None = should not be readable)."""
    t = doc["truth"]
    if doc_type == "coi":
        values: dict[str, Any] = {
            "insured_name": t["insured_name"],
            "certificate_holder_name": contractor if t["certificate_holder"].startswith(contractor)
            else t["certificate_holder"],
            "gl.each_occurrence": t["gl"]["each_occurrence"],
            "gl.general_aggregate": t["gl"]["general_aggregate"],
            # Layout B has no ADDL INSD column, so the right answer there is "not shown"
            "gl.addl_insd": None if doc["layout"] == "B" else t["gl"]["addl_insd"],
            "gl.eff": t["gl"]["eff"],
            "gl.exp": t["gl"]["exp"],
            "auto.combined_single_limit": t["auto"]["combined_single_limit"],
            "auto.exp": t["auto"]["exp"],
            "wc.statutory": t["wc"]["statutory"],
            "wc.el_each_accident": t["wc"]["el_each_accident"],
            "wc.exp": t["wc"]["exp"],
            "description_names_contractor_as_additional_insured":
                contractor in t["description"] and NAMED_AS_INSURED in t["description"],
        }
    elif doc_type == "w9":
        values = {
            "legal_name": t["legal_name"],
            "tin_present": bool(t["tin"]),
            "tin_last4": t["tin"][-4:] or None,
            "signed": t["signed"],
            "signed_date": t["signed_date"] or None,
        }
    else:
        values = {k: t[k] for k in (
            "waiver_type", "claimant", "customer", "project_name", "through_date", "amount", "signed")}
    for name in doc.get("unreadable_fields", []):
        values[name] = None
    return {k: to_text(v) for k, v in values.items()}


def to_text(value: Any) -> str | None:
    """How a value is stored in the database."""
    if value is None:
        return None
    return str(value).lower() if isinstance(value, bool) else str(value)
