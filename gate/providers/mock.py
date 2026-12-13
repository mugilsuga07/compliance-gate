"""Pretends to be an AI by returning the answer key, so the whole pipeline runs offline.

Its extraction accuracy is perfect by construction and therefore means nothing.
"""
from __future__ import annotations

from gate.providers.base import DocumentInput, ProviderError, ProviderResult
from gate.settings import Settings
from gate.truth import expected_fields, load_cases


class MockProvider:
    def __init__(self, settings: Settings) -> None:
        self._contractor = settings.rules["company"]["legal_name"]
        self._docs = {d["file"]: d for case in load_cases(settings.answer_key)
                      for d in case["documents"].values() if d}

    def extract(self, document: DocumentInput) -> ProviderResult:
        doc = self._docs.get(document.file_path.removeprefix("documents/"))
        if doc is None:
            raise ProviderError("mock mode only knows the documents in the answer key")
        unreadable = doc.get("unreadable_fields", [])
        return ProviderResult({
            name: {"value": value, "confidence": 0.0 if name in unreadable else 0.99,
                   "source_page": 1, "source_text": "mock"}
            for name, value in expected_fields(document.doc_type, doc, self._contractor).items()})
