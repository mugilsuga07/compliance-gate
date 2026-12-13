"""Loads configuration from .env and config/rules.yaml."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
PROVIDERS = ("mock", "openai", "anthropic")


@dataclass(frozen=True)
class Settings:
    """Everything the pipeline needs to know about where it runs and which rules apply."""

    root: Path
    provider: str
    as_of: date
    rules: dict[str, Any]
    rules_version: str
    openai_model: str = ""
    openai_image_detail: str = "high"
    anthropic_model: str = ""
    # repr=False so a key can never appear in a log line or traceback
    openai_api_key: str = field(default="", repr=False)
    anthropic_api_key: str = field(default="", repr=False)

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def db_path(self) -> Path:
        return self.data / "compliance.db"

    @property
    def outputs(self) -> Path:
        return self.root / "outputs"

    @property
    def cache(self) -> Path:
        return self.root / ".cache"

    @property
    def answer_key(self) -> Path:
        return self.data / "answer_key.json"

    @property
    def model(self) -> str:
        """The model name recorded against every extraction."""
        return {"mock": "mock", "openai": self.openai_model, "anthropic": self.anthropic_model}[self.provider]


def load_settings(root: Path = ROOT, **overrides: Any) -> Settings:
    """Read .env (real environment variables win) and rules.yaml."""
    env = {**dotenv_values(root / ".env"), **os.environ}

    def get(key: str, default: str = "") -> str:
        return (env.get(key) or default).strip()

    rules_bytes = (root / "config" / "rules.yaml").read_bytes()
    values: dict[str, Any] = dict(
        root=root,
        provider=get("LLM_PROVIDER", "mock").lower(),
        as_of=date.fromisoformat(get("AS_OF_DATE", "2026-12-15")),
        rules=yaml.safe_load(rules_bytes),
        rules_version=hashlib.sha256(rules_bytes).hexdigest()[:12],
        openai_model=get("OPENAI_MODEL"),
        openai_image_detail=get("OPENAI_IMAGE_DETAIL", "high"),
        anthropic_model=get("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
        openai_api_key=get("OPENAI_API_KEY"),
        anthropic_api_key=get("ANTHROPIC_API_KEY"),
    )
    values.update(overrides)
    if values["provider"] not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER must be one of {', '.join(PROVIDERS)}, not '{values['provider']}'")
    return Settings(**values)
