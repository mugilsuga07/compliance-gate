"""Plain-English wording for every reason code: one line for finance, one request for the subcontractor."""
from __future__ import annotations

from typing import Any

DOC_LABELS = {"coi": "insurance certificate", "w9": "W-9", "lien_waiver": "lien waiver"}

FIELD_LABELS = {
    "insured_name": "insured company name", "certificate_holder_name": "certificate holder",
    "gl.each_occurrence": "general liability limit per incident",
    "gl.general_aggregate": "general liability total limit",
    "gl.addl_insd": "additional insured box", "gl.eff": "general liability start date",
    "gl.exp": "general liability expiry date", "auto.combined_single_limit": "auto liability limit",
    "auto.exp": "auto liability expiry date", "wc.statutory": "workers' compensation cover",
    "wc.el_each_accident": "employer's liability limit", "wc.exp": "workers' compensation expiry date",
    "description_names_contractor_as_additional_insured": "additional insured wording",
    "legal_name": "legal name", "tin_present": "tax ID", "tin_last4": "last four digits of the tax ID",
    "signed": "signature", "signed_date": "signature date", "waiver_type": "type of waiver",
    "claimant": "subcontractor name", "customer": "customer name", "project_name": "project name",
    "through_date": "'work through' date", "amount": "payment amount",
}

# code: (what finance sees, what the subcontractor is asked to do)
TEXT: dict[str, tuple[str, str]] = {
    "COI_MISSING": (
        "No insurance certificate on file.",
        "Please ask your insurance agent to send us a certificate of insurance showing your current policies."),
    "COI_EXPIRED": (
        "Insurance has expired: {policies}.",
        "Your insurance certificate shows cover that has ended ({policies}). Please ask your insurance agent to send "
        "a renewed certificate showing current policy dates."),
    "COI_EXPIRING_URGENT": (
        "Insurance expires in {days}, on {date}.",
        "Your insurance certificate runs out on {date}. Please ask your insurance agent to send the renewed "
        "certificate this week so your next payment isn't delayed."),
    "COI_EXPIRING_SOON": (
        "Insurance expires in {days}, on {date}.",
        "Your insurance certificate runs out on {date}. Please ask your insurance agent to send the renewed "
        "certificate before then."),
    "GL_LIMIT_LOW": (
        "General liability cover is too low: {found}.",
        "Your general liability cover is below the amount this project requires ({found}). Please ask your insurance "
        "agent about raising the limits, then send us an updated certificate."),
    "AUTO_LIMIT_LOW": (
        "Auto liability cover is too low: {found}.",
        "Your auto liability cover is below the amount this project requires ({found}). Please ask your insurance "
        "agent about raising the limit, then send us an updated certificate."),
    "WC_MISSING": (
        "Workers' compensation cover is missing or too low: {found}.",
        "We couldn't confirm the workers' compensation cover this project requires ({found}). Please ask your "
        "insurance agent to send an updated certificate that shows it."),
    "ADDL_INSURED_MISSING": (
        "{contractor} is not named as an additional insured.",
        "Please ask your insurance agent to add {contractor} as an additional insured on your general liability "
        "policy and send us the updated certificate."),
    "CERT_HOLDER_WRONG": (
        "The certificate is made out to \"{found}\", not {contractor}.",
        "Your insurance certificate is made out to \"{found}\". Please ask your insurance agent to reissue it with "
        "{contractor} as the certificate holder."),
    "CERT_HOLDER_NAME_CLOSE": (
        "The certificate holder is written as \"{found}\", slightly different from {contractor}.",
        "Your insurance certificate is made out to \"{found}\". Please ask your insurance agent to correct the "
        "certificate holder to {contractor}."),
    "INSURED_NAME_MISMATCH": (
        "The certificate insures \"{found}\", not {vendor}.",
        "The insurance certificate we have is for \"{found}\", but our records show you as {vendor}. Please send a "
        "certificate in your company's name, or let us know if your name has changed."),
    "INSURED_NAME_CLOSE": (
        "The certificate insures \"{found}\", slightly different from our record, {vendor}.",
        "Your insurance certificate shows the name \"{found}\" and our records show {vendor}. Please tell us which "
        "is correct."),
    "W9_MISSING": (
        "No W-9 on file.",
        "Please send us a completed and signed W-9. The blank form is free on the IRS website."),
    "W9_UNSIGNED": (
        "The W-9 is not signed.",
        "The W-9 you sent isn't signed. Please sign and date it, then send it back to us."),
    "W9_TIN_MISSING": (
        "The W-9 has no tax ID.",
        "The W-9 you sent doesn't show a tax ID number. Please complete that section and send us a new signed copy."),
    "W9_NAME_MISMATCH": (
        "The W-9 says \"{found}\"; our record says {vendor}.",
        "Your W-9 shows the name \"{found}\" and our records show {vendor}. Please tell us which is correct, or send "
        "an updated W-9 if the form needs changing."),
    "W9_NAME_DIFFERENT": (
        "The W-9 is for a different name: \"{found}\", not {vendor}.",
        "The W-9 we have is for \"{found}\", but our records show you as {vendor}. Please send a signed W-9 in your "
        "company's legal name."),
    "WAIVER_MISSING": (
        "No lien waiver for this bill.",
        "Please send a signed conditional lien waiver for {amount_due}, covering work through {period_end}."),
    "WAIVER_UNSIGNED": (
        "The lien waiver is not signed.",
        "The lien waiver you sent isn't signed. Please sign it and send it back to us."),
    "WAIVER_WRONG_TYPE": (
        "The lien waiver is the wrong type ({found}); it must be conditional until payment is made.",
        "The lien waiver you sent says you have already been paid. To protect you, please send a conditional progress "
        "waiver instead, which only takes effect once you receive the payment."),
    "WAIVER_AMOUNT_MISMATCH": (
        "The lien waiver is for {found}, but the payment due is {amount_due}.",
        "Your lien waiver shows {found}, but this payment is {amount_due}. Please send a corrected, signed waiver for "
        "{amount_due}."),
    "WAIVER_PERIOD_MISMATCH": (
        "The lien waiver covers work through {found}, but this bill runs through {period_end}.",
        "Your lien waiver covers work through {found}, but this bill runs through {period_end}. Please send a "
        "corrected, signed waiver with the date {period_end}."),
    "WAIVER_PROJECT_MISMATCH": (
        "The lien waiver is for a different project: \"{found}\".",
        "The lien waiver you sent names the project \"{found}\". Please send a signed waiver for {project}."),
    "LOW_CONFIDENCE_FIELD": (
        "A person needs to check this document. Could not clearly read: {found}.",
        "We couldn't clearly read part of what you sent: {found}. Please send a cleaner copy; a PDF straight from "
        "the source is best."),
    "EXTRACTION_FAILED": (
        "The system could not read: {found}. Run it again or check the document by hand.",
        "We had trouble opening your {found}. Please send it again as a PDF."),
}


def explain(code: str, detail: dict[str, Any]) -> str:
    """The one-line explanation for finance."""
    return TEXT[code][0].format(**detail)


def how_to_fix(code: str, detail: dict[str, Any]) -> str:
    """The friendly request for the subcontractor."""
    return TEXT[code][1].format(**detail)


def long_date(value: Any) -> str:
    """2026-11-30 -> 'November 30, 2026'."""
    return f"{value:%B} {value.day}, {value.year}"


def plural_days(days: int) -> str:
    return "0 days (today)" if days == 0 else f"{days} day{'' if days == 1 else 's'}"


def join_words(words: list[str]) -> str:
    """['a', 'b', 'c'] -> 'a, b and c'."""
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
