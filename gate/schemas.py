"""The exact facts the AI is asked to read from each document.

Attribute names use "__" where the stored field name uses "." (gl__exp -> gl.exp).
Dates and amounts stay as printed; gate/parsing.py normalises them.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

WaiverType = Literal["conditional_progress", "unconditional_progress", "conditional_final", "unconditional_final"]


class _Evidence(BaseModel):
    """What every extracted value carries: how sure the AI is and where it read it."""

    model_config = ConfigDict(extra="forbid")
    confidence: float
    source_page: int | None
    source_text: str | None


class TextField(_Evidence):
    value: str | None


class BoolField(_Evidence):
    value: bool | None


class WaiverTypeField(_Evidence):
    value: WaiverType | None


class _Document(BaseModel):
    model_config = ConfigDict(extra="forbid")

    def by_field_name(self) -> dict[str, _Evidence]:
        """The fields keyed by their stored (dotted) name."""
        return {name.replace("__", "."): getattr(self, name) for name in type(self).model_fields}


class CoiExtraction(_Document):
    insured_name: TextField
    certificate_holder_name: TextField
    gl__each_occurrence: TextField
    gl__general_aggregate: TextField
    gl__addl_insd: BoolField
    gl__eff: TextField
    gl__exp: TextField
    auto__combined_single_limit: TextField
    auto__exp: TextField
    wc__statutory: BoolField
    wc__el_each_accident: TextField
    wc__exp: TextField
    description_names_contractor_as_additional_insured: BoolField


class W9Extraction(_Document):
    legal_name: TextField
    tin_present: BoolField
    tin_last4: TextField
    signed: BoolField
    signed_date: TextField


class LienWaiverExtraction(_Document):
    waiver_type: WaiverTypeField
    claimant: TextField
    customer: TextField
    project_name: TextField
    through_date: TextField
    amount: TextField
    signed: BoolField


SCHEMAS: dict[str, type[_Document]] = {
    "coi": CoiExtraction, "w9": W9Extraction, "lien_waiver": LienWaiverExtraction}


def field_names(doc_type: str) -> list[str]:
    """Stored field names for one document type."""
    return [n.replace("__", ".") for n in SCHEMAS[doc_type].model_fields]
