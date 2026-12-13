"""The interface every AI provider implements. Nothing outside this folder knows which one is in use."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class ProviderConfigError(RuntimeError):
    """The provider cannot work at all (missing key, bad key, unknown model). Stops the run."""


class ProviderError(RuntimeError):
    """One document could not be read. The run continues and that pay app goes on HOLD."""


@dataclass(frozen=True)
class DocumentInput:
    """One document, ready to be read. file_path is relative to data/ and is never sent to an AI service."""

    doc_type: str
    images: list[bytes]
    text: str
    file_path: str


@dataclass(frozen=True)
class ProviderResult:
    """field name -> {value, confidence, source_page, source_text}, plus the tokens used."""

    fields: dict[str, dict[str, Any]]
    input_tokens: int = 0
    output_tokens: int = 0


class Provider(Protocol):
    def extract(self, document: DocumentInput) -> ProviderResult: ...
