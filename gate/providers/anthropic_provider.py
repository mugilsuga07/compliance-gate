"""Reads documents with a Claude model. Same interface as OpenAI; untested until a key is available."""
from __future__ import annotations

import base64
from typing import Any

import anthropic

from gate.prompts import load_prompt
from gate.providers.base import DocumentInput, ProviderConfigError, ProviderError, ProviderResult
from gate.schemas import SCHEMAS
from gate.settings import Settings

FATAL = (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError)


class AnthropicProvider:
    def __init__(self, settings: Settings) -> None:
        if not settings.anthropic_api_key:
            raise ProviderConfigError("ANTHROPIC_API_KEY is empty. Put your key in .env, or set LLM_PROVIDER=mock.")
        self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=0, timeout=180)
        self._model = settings.anthropic_model

    def extract(self, document: DocumentInput) -> ProviderResult:
        content: list[dict[str, Any]] = [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(image).decode()}}
            for image in document.images]
        content.append({"type": "text",
                        "text": f"Text layer:\n{document.text}" if document.text.strip()
                        else "This document is a scan with no text layer. Read the images."})
        try:
            message = self._client.messages.parse(
                model=self._model, max_tokens=16000, system=load_prompt(document.doc_type),
                messages=[{"role": "user", "content": content}], output_format=SCHEMAS[document.doc_type])
        except FATAL as exc:
            raise ProviderConfigError(f"Anthropic rejected the request ({type(exc).__name__}). "
                                      "Check ANTHROPIC_API_KEY and ANTHROPIC_MODEL in .env.") from exc
        except anthropic.AnthropicError as exc:
            raise ProviderError(f"Anthropic call failed: {type(exc).__name__}") from exc
        if message.parsed_output is None:
            raise ProviderError(f"no structured answer (stop reason: {message.stop_reason})")
        return ProviderResult(
            {name: f.model_dump() for name, f in message.parsed_output.by_field_name().items()},
            message.usage.input_tokens, message.usage.output_tokens)
