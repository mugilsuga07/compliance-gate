"""The payment rules. Plain, deterministic code: no AI, no database, no clock.

Confidence comes first. If a rule needs a field that is missing, unparseable or below the confidence threshold,
that rule is skipped and the field is listed under one LOW_CONFIDENCE_FIELD hold. A problem that clearly readable
fields prove on their own (say, an expired auto policy) is still reported.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, TypeVar

from gate.messages import DOC_LABELS, FIELD_LABELS, explain, join_words, long_date, plural_days
from gate.names import normalise, same_project, similarity
from gate.parsing import format_cents, parse_bool, parse_cents, parse_date

T = TypeVar("T")
HOLD, WARN, READY = "HOLD", "WARN", "READY"


@dataclass(frozen=True)
class Reason:
    """One finding: what is wrong, how serious it is, and the values behind it."""

    code: str
    severity: str
    message: str
    detail: dict[str, Any] = field(default_factory=dict)
    documents: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FieldValue:
    value: str | None
    confidence: float


@dataclass(frozen=True)
class DocumentFacts:
    """What was read from one received document. failed=True means the AI could not read it at all."""

    fields: Mapping[str, FieldValue] = field(default_factory=dict)
    failed: bool = False


class _Checker:
    """Collects reasons for one pay app and remembers every field that could not be trusted."""

    def __init__(self, min_confidence: float, context: dict[str, Any]) -> None:
        self.reasons: list[Reason] = []
        self.unsure: list[tuple[str, str]] = []
        self.min_confidence = min_confidence
        self.context = context

    def add(self, code: str, severity: str, *documents: str, **detail: Any) -> None:
        detail = {**self.context, **detail}
        self.reasons.append(Reason(code, severity, explain(code, detail), detail, list(documents)))

    def read(self, doc_type: str, facts: DocumentFacts, name: str, parse: Callable[[str], T | None]) -> T | None:
        """The parsed value, or None after noting that this field cannot be trusted."""
        f = facts.fields.get(name)
        if f is not None and f.value is not None and f.confidence >= self.min_confidence:
            parsed = parse(f.value)
            if parsed is not None:
                return parsed
        if (doc_type, name) not in self.unsure:
            self.unsure.append((doc_type, name))
        return None


def check_pay_app(pay_app: Mapping[str, Any], documents: Mapping[str, DocumentFacts], vendor: Mapping[str, Any],
                  rules: Mapping[str, Any], as_of: date) -> list[Reason]:
    """Every reason this bill should be held or followed up. An empty list means it is ready to pay."""
    c = _Checker(rules["extraction"]["min_confidence_for_decision"], {
        "vendor": vendor["vendor_name"], "contractor": rules["company"]["legal_name"],
        "project": pay_app["project_name"],
        "amount_due": format_cents(parse_cents(pay_app["amount_due_this_period"]) or 0),
        "period_end": long_date(date.fromisoformat(pay_app["billing_period_end"]))})

    failed = [d for d, facts in documents.items() if facts.failed]
    if failed:
        c.add("EXTRACTION_FAILED", HOLD, *failed, found=", ".join(DOC_LABELS[d] for d in failed))

    for doc_type, missing_code, required, check in (
        ("coi", "COI_MISSING", True, lambda f: _check_coi(c, f, vendor, rules, as_of)),
        ("w9", "W9_MISSING", rules["w9"]["required"], lambda f: _check_w9(c, f, vendor, rules)),
        ("lien_waiver", "WAIVER_MISSING", rules["lien_waiver"]["required_for_each_pay_app"],
         lambda f: _check_waiver(c, f, pay_app, rules)),
    ):
        facts = documents.get(doc_type)
        if facts is None:
            if required:
                c.add(missing_code, HOLD, doc_type)
        elif not facts.failed:
            check(facts)

    if c.unsure:
        c.add("LOW_CONFIDENCE_FIELD", HOLD, *dict.fromkeys(d for d, _ in c.unsure),
              found=", ".join(f"{FIELD_LABELS[n]} ({DOC_LABELS[d]})" for d, n in c.unsure),
              fields=[f"{d}:{n}" for d, n in c.unsure])
    return c.reasons


def decide(reasons: list[Reason]) -> str:
    """HOLD beats WARN beats READY."""
    severities = {r.severity for r in reasons}
    return HOLD if HOLD in severities else WARN if WARN in severities else READY


# ------------------------------------------------------------------ insurance certificate
def _check_coi(c: _Checker, f: DocumentFacts, vendor: Mapping[str, Any], rules: Mapping[str, Any],
               as_of: date) -> None:
    ins = rules["insurance"]
    has_wc = _check_workers_comp(c, f, ins["workers_comp"])
    policies = {"gl.exp": "general liability", "auto.exp": "auto liability"}
    if has_wc:
        policies["wc.exp"] = "workers' compensation"
    _check_expiry(c, f, policies, ins["expiry"], as_of)

    gl = ins["general_liability"]
    low = [text for name, minimum, label in (
        ("gl.each_occurrence", gl["each_occurrence_min"], "per incident"),
        ("gl.general_aggregate", gl["aggregate_min"], "in total"))
        if (text := _below(c, f, name, minimum, label))]
    if low:
        c.add("GL_LIMIT_LOW", HOLD, "coi", found="; ".join(low))
    auto = _below(c, f, "auto.combined_single_limit", ins["auto_liability"]["combined_single_limit_min"],
                  "combined limit")
    if auto:
        c.add("AUTO_LIMIT_LOW", HOLD, "coi", found=auto)

    if gl["additional_insured_required"]:
        _check_additional_insured(c, f)

    minimum = rules["name_matching"]["min_similarity"]
    if ins["certificate_holder_must_be_contractor"]:
        holder = c.read("coi", f, "certificate_holder_name", str)
        if holder is not None:
            score = max(similarity(holder, alias) for alias in rules["company"]["name_aliases"])
            if score < minimum:
                c.add("CERT_HOLDER_WRONG", HOLD, "coi", found=holder)
            elif score < 1.0:
                c.add("CERT_HOLDER_NAME_CLOSE", WARN, "coi", found=holder)
    insured = c.read("coi", f, "insured_name", _company_name)
    if insured is not None:
        score = similarity(insured, vendor["vendor_name"])
        if score < minimum:
            c.add("INSURED_NAME_MISMATCH", HOLD, "coi", found=insured)
        elif score < 1.0:
            c.add("INSURED_NAME_CLOSE", WARN, "coi", found=insured)


def _check_workers_comp(c: _Checker, f: DocumentFacts, wc: Mapping[str, Any]) -> bool:
    """Checks the workers' comp policy. Returns False when there clearly is none, so its dates are not needed."""
    if wc["statutory_required"]:
        statutory = c.read("coi", f, "wc.statutory", parse_bool)
        if statutory is False:
            c.add("WC_MISSING", HOLD, "coi", found="statutory cover is not shown")
            return False
    low = _below(c, f, "wc.el_each_accident", wc["employers_liability_each_accident_min"],
                 "employer's liability per accident")
    if low:
        c.add("WC_MISSING", HOLD, "coi", found=low)
    return True


def _check_expiry(c: _Checker, f: DocumentFacts, policies: Mapping[str, str], windows: Mapping[str, int],
                  as_of: date) -> None:
    dates = {name: c.read("coi", f, name, parse_date) for name in policies}
    expired: dict[date, list[str]] = {}
    for name, d in dates.items():
        if d and d < as_of:
            expired.setdefault(d, []).append(policies[name])
    if expired:
        c.add("COI_EXPIRED", HOLD, "coi", policies="; ".join(
            f"{join_words(names)} ended {long_date(d)}" for d, names in sorted(expired.items())))
        return
    known = [d for d in dates.values() if d]
    if len(known) < len(dates):
        return                                   # the earliest expiry is unknown, so no warning can be worked out
    earliest = min(known)
    days = (earliest - as_of).days
    detail = {"days": plural_days(days), "date": long_date(earliest)}
    if days <= windows["urgent_if_expires_within_days"]:
        c.add("COI_EXPIRING_URGENT", WARN, "coi", **detail)
    elif days <= windows["warn_if_expires_within_days"]:
        c.add("COI_EXPIRING_SOON", WARN, "coi", **detail)


def _check_additional_insured(c: _Checker, f: DocumentFacts) -> None:
    """Either the ADDL INSD box or the description is enough.

    Some certificates have no such box. The AI reports that as an empty value it is sure about, which counts as
    "not ticked"; an empty value it is unsure about means the box could not be read.
    """
    names = ("gl.addl_insd", "description_names_contractor_as_additional_insured")
    sure = {n: v for n in names if (v := f.fields.get(n)) and v.confidence >= c.min_confidence}
    if any(parse_bool(v.value) for v in sure.values()):
        return
    no_such_box = names[0] in sure and sure[names[0]].value is None
    answers = [c.read("coi", f, n, parse_bool) for n in names if not (n == names[0] and no_such_box)]
    if None not in answers:
        c.add("ADDL_INSURED_MISSING", HOLD, "coi")


def _below(c: _Checker, f: DocumentFacts, name: str, minimum_dollars: int, label: str) -> str | None:
    """Text describing the shortfall when a limit is below the minimum."""
    cents = c.read("coi", f, name, parse_cents)
    if cents is None or cents >= minimum_dollars * 100:
        return None
    return f"${cents // 100:,} {label}, ${minimum_dollars:,} needed"


# ------------------------------------------------------------------ W-9
def _check_w9(c: _Checker, f: DocumentFacts, vendor: Mapping[str, Any], rules: Mapping[str, Any]) -> None:
    w9 = rules["w9"]
    if w9["must_be_signed"] and c.read("w9", f, "signed", parse_bool) is False:
        c.add("W9_UNSIGNED", HOLD, "w9")
    if w9["tin_required"] and c.read("w9", f, "tin_present", parse_bool) is False:
        c.add("W9_TIN_MISSING", HOLD, "w9")
    if w9["legal_name_must_match_vendor"]:
        name = c.read("w9", f, "legal_name", _company_name)
        if name is not None:
            score = similarity(name, vendor["vendor_name"])
            if score < rules["name_matching"]["min_similarity"]:
                c.add("W9_NAME_DIFFERENT", HOLD, "w9", found=name)
            elif score < 1.0:
                c.add("W9_NAME_MISMATCH", WARN, "w9", found=name)


# ------------------------------------------------------------------ lien waiver
def _check_waiver(c: _Checker, f: DocumentFacts, pay_app: Mapping[str, Any], rules: Mapping[str, Any]) -> None:
    lw = rules["lien_waiver"]
    if lw["must_be_signed"] and c.read("lien_waiver", f, "signed", parse_bool) is False:
        c.add("WAIVER_UNSIGNED", HOLD, "lien_waiver")
    kind = c.read("lien_waiver", f, "waiver_type", str)
    if kind is not None and kind not in lw["allowed_types_before_payment"]:
        c.add("WAIVER_WRONG_TYPE", HOLD, "lien_waiver", found=kind.replace("_", " "))
    if lw["amount_must_equal_payment_due"]:
        amount = c.read("lien_waiver", f, "amount", parse_cents)
        due = parse_cents(pay_app["amount_due_this_period"])
        tolerance = parse_cents(lw["amount_tolerance_dollars"]) or 0
        if amount is not None and (due is None or abs(amount - due) > tolerance):
            c.add("WAIVER_AMOUNT_MISMATCH", HOLD, "lien_waiver", found=format_cents(amount))
    if lw["through_date_must_equal_billing_period_end"]:
        through = c.read("lien_waiver", f, "through_date", parse_date)
        if through is not None and through != date.fromisoformat(pay_app["billing_period_end"]):
            c.add("WAIVER_PERIOD_MISMATCH", HOLD, "lien_waiver", found=long_date(through))
    if lw["project_must_match"]:
        project = c.read("lien_waiver", f, "project_name", str)
        if project is not None and not same_project(project, pay_app["project_name"], pay_app["project_id"]):
            c.add("WAIVER_PROJECT_MISMATCH", HOLD, "lien_waiver", found=project)


def _company_name(text: str) -> str | None:
    """A name with no letters left after cleaning up cannot be compared."""
    return text if normalise(text) else None
