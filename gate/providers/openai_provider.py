"""Reads documents with an OpenAI vision model (Responses API, strict structured output)."""
from __future__ import annotations

import base64

import openai

from gate.prompts import load_prompt
from gate.providers.base import DocumentInput, ProviderConfigError, ProviderError, ProviderResult
from gate.schemas import SCHEMAS
from gate.settings import Settings

FATAL = (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError)


def make_client(settings: Settings) -> openai.OpenAI:
    if not settings.openai_api_key:
        raise ProviderConfigError("OPENAI_API_KEY is empty. Put your key in .env, or set LLM_PROVIDER=mock.")
    # Retries are handled in gate/extract.py, so they are the same for every provider
    return openai.OpenAI(api_key=settings.openai_api_key, max_retries=0, timeout=180)


class OpenAIProvider:
    def __init__(self, settings: Settings) -> None:
        self._client = make_client(settings)
        if not settings.openai_model:
            raise ProviderConfigError("OPENAI_MODEL is empty. Run 'make models', then set one in .env.")
        self._model = settings.openai_model
        self._detail = settings.openai_image_detail

    def extract(self, document: DocumentInput) -> ProviderResult:
        content: list[dict[str, str]] = [
            {"type": "input_image", "detail": self._detail,
             "image_url": "data:image/png;base64," + base64.b64encode(image).decode()}
            for image in document.images]
        content.append({"type": "input_text",
                        "text": f"Text layer:\n{document.text}" if document.text.strip()
                        else "This document is a scan with no text layer. Read the images."})
        try:
            response = self._client.responses.parse(
                model=self._model, instructions=load_prompt(document.doc_type),
                input=[{"role": "user", "content": content}],
                text_format=SCHEMAS[document.doc_type], store=False)
        except openai.RateLimitError as exc:
            if exc.code == "insufficient_quota":
                raise ProviderConfigError("OpenAI says this account has no credit left.") from exc
            raise ProviderError("OpenAI rate limit reached") from exc
        except FATAL as exc:
            raise ProviderConfigError(f"OpenAI rejected the request ({type(exc).__name__}). "
                                      "Check OPENAI_API_KEY and OPENAI_MODEL in .env.") from exc
        except openai.OpenAIError as exc:
            raise ProviderError(f"OpenAI call failed: {type(exc).__name__}") from exc
        if response.output_parsed is None:
            raise ProviderError(f"no structured answer (status: {response.status})")
        usage = response.usage
        return ProviderResult(
            {name: f.model_dump() for name, f in response.output_parsed.by_field_name().items()},
            usage.input_tokens if usage else 0, usage.output_tokens if usage else 0)


def list_models(settings: Settings) -> list[str]:
    """General-purpose GPT models available to this key, newest first."""
    skip = ("audio", "realtime", "image", "tts", "transcribe", "search", "instruct", "codex", "embedding",
            "live", "healthcare")
    try:
        models = make_client(settings).models.list().data
    except openai.OpenAIError as exc:
        raise ProviderConfigError(f"Could not list models ({type(exc).__name__}). Check OPENAI_API_KEY.") from exc
    return [m.id for m in sorted(models, key=lambda m: -m.created)
            if m.id.startswith("gpt-") and not any(s in m.id for s in skip)]
