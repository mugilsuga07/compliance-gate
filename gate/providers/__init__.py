"""Chooses the AI provider named in LLM_PROVIDER."""
from __future__ import annotations

from gate.providers.base import DocumentInput, Provider, ProviderConfigError, ProviderError, ProviderResult
from gate.settings import Settings

__all__ = ["DocumentInput", "Provider", "ProviderConfigError", "ProviderError", "ProviderResult", "get_provider"]


def get_provider(settings: Settings) -> Provider:
    """Build the configured provider, or explain what is missing."""
    if settings.provider == "mock":
        from gate.providers.mock import MockProvider
        return MockProvider(settings)
    if settings.provider == "openai":
        from gate.providers.openai_provider import OpenAIProvider
        return OpenAIProvider(settings)
    from gate.providers.anthropic_provider import AnthropicProvider
    return AnthropicProvider(settings)
