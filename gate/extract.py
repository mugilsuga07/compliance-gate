"""Has the AI read every document and stores what it found."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from gate import db
from gate.pdf import read_pdf
from gate.privacy import last4, mask_tins
from gate.prompts import PROMPT_VERSION
from gate.providers import DocumentInput, Provider, ProviderConfigError, ProviderResult, get_provider
from gate.schemas import field_names
from gate.settings import Settings
from gate.truth import to_text

RETRIES = 2
WORKERS = 4


@dataclass
class ExtractionSummary:
    """What one extraction run did and what it cost."""

    documents: int = 0
    from_cache: int = 0
    errors: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Outcome:
    """The result for a single document."""

    result: ProviderResult | None
    from_cache: bool = False
    error: str | None = None


def cache_path(settings: Settings, doc_type: str, sha256: str) -> Path:
    """Same file + provider + model + prompt version = same answer, so it is only paid for once."""
    key = "|".join((sha256, doc_type, settings.provider, settings.model, PROMPT_VERSION))
    return settings.cache / f"{hashlib.sha256(key.encode()).hexdigest()}.json"


def clean(doc_type: str, result: ProviderResult) -> ProviderResult:
    """Make the answer safe to store: text values, confidence within 0-1, and never a full tax ID."""
    cleaned: dict[str, dict[str, Any]] = {}
    for name in field_names(doc_type):
        raw = result.fields.get(name) or {}
        value, source = to_text(raw.get("value")), to_text(raw.get("source_text"))
        if value is not None and not value.strip():
            value = None
        if doc_type == "w9":
            if name == "tin_last4" and value:
                value = last4(value)
            value = mask_tins(value) if value else value
            source = mask_tins(source) if source else source
        cleaned[name] = {"value": value, "confidence": min(1.0, max(0.0, float(raw.get("confidence") or 0))),
                         "source_page": raw.get("source_page"), "source_text": source}
    return ProviderResult(cleaned, result.input_tokens, result.output_tokens)


def read_document(settings: Settings, provider: Provider, doc: sqlite3.Row, backoff: float = 1.0) -> Outcome:
    """Read one document, from the cache when possible, retrying twice on failure. Does not touch the database."""
    path = settings.data / doc["file_path"]
    try:
        if hashlib.sha256(path.read_bytes()).hexdigest() != doc["sha256"]:
            return Outcome(None, error="the file changed after it was received; rebuild with 'make demo'")
        cached = cache_path(settings, doc["doc_type"], doc["sha256"])
        if cached.exists():
            return Outcome(ProviderResult(**json.loads(cached.read_text())), from_cache=True)
        content = read_pdf(path, mask_tax_ids=doc["doc_type"] == "w9")
    except Exception as exc:  # a missing, damaged or password-protected file must not stop the others
        return Outcome(None, error=f"could not open the file: {type(exc).__name__}")

    document = DocumentInput(doc["doc_type"], content.images, content.text, doc["file_path"])
    error = ""
    for attempt in range(RETRIES + 1):
        if attempt:
            time.sleep(backoff * 2 ** attempt)
        try:
            result = clean(doc["doc_type"], provider.extract(document))
        except ProviderConfigError:
            raise
        except ValidationError:
            error = "the AI's answer did not match the expected format"
        except Exception as exc:
            error = mask_tins(f"{type(exc).__name__}: {exc}")[:300]
        else:
            cached.parent.mkdir(exist_ok=True)
            cached.write_text(json.dumps(asdict(result)))
            return Outcome(result)
    return Outcome(None, error=error)


def extract_all(settings: Settings, con: sqlite3.Connection, provider: Provider | None = None,
                backoff: float = 1.0) -> ExtractionSummary:
    """Read every received document. One failure never stops the rest."""
    provider = provider or get_provider(settings)
    docs = db.documents(con)
    summary = ExtractionSummary(documents=len(docs))

    def timed(doc: sqlite3.Row) -> tuple[str, Outcome]:
        return db.now(), read_document(settings, provider, doc, backoff)

    # The AI calls run side by side; all database writes stay in this thread
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = [(doc, pool.submit(timed, doc)) for doc in docs]
        try:
            for doc, future in futures:
                started, outcome = future.result()
                _store(con, settings, doc, started, outcome, summary)
                con.commit()
        except ProviderConfigError:
            pool.shutdown(cancel_futures=True)
            raise
    return summary


def _store(con: sqlite3.Connection, settings: Settings, doc: sqlite3.Row, started: str, outcome: Outcome,
           summary: ExtractionSummary) -> None:
    """Write one extraction run, its fields, the document status and an audit entry."""
    result, status = outcome.result, "ok" if outcome.result else "error"
    tokens_in = result.input_tokens if result and not outcome.from_cache else 0
    tokens_out = result.output_tokens if result and not outcome.from_cache else 0
    run_id = con.execute(
        """INSERT INTO extraction_runs (document_id, model, prompt_version, started_at, finished_at, status, error,
                                        from_cache, input_tokens, output_tokens) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (doc["document_id"], settings.model, PROMPT_VERSION, started, db.now(), status, outcome.error,
         int(outcome.from_cache), tokens_in, tokens_out)).lastrowid
    if result:
        con.executemany(
            """INSERT INTO extracted_fields (run_id, document_id, field_name, value, confidence, source_page,
                                             source_text) VALUES (?,?,?,?,?,?,?)""",
            [(run_id, doc["document_id"], name, f["value"], f["confidence"], f["source_page"], f["source_text"])
             for name, f in result.fields.items()])
    con.execute("UPDATE documents SET status=? WHERE document_id=?",
                ("extracted" if result else "failed", doc["document_id"]))
    db.audit(con, "agent", "extract_document", "documents", doc["document_id"],
             {"run_id": run_id, "model": settings.model, "prompt_version": PROMPT_VERSION, "status": status,
              "from_cache": outcome.from_cache, **({"error": outcome.error} if outcome.error else {})})
    summary.from_cache += outcome.from_cache
    summary.errors += status == "error"
    summary.input_tokens += tokens_in
    summary.output_tokens += tokens_out


def cost_line(settings: Settings, summary: ExtractionSummary) -> str:
    """A one-line estimate of what the run cost, from the prices in config/pricing.yaml."""
    if settings.provider == "mock":
        return "AI cost: $0.00 (mock mode, no AI was called)"
    tokens = f"{summary.input_tokens:,} input + {summary.output_tokens:,} output tokens"
    path = settings.root / "config" / "pricing.yaml"
    prices = yaml.safe_load(path.read_text())["usd_per_million_tokens"] if path.exists() else {}
    price = prices.get(settings.model)
    if not price:
        return f"AI usage: {tokens} (add {settings.model} to config/pricing.yaml for a cost estimate)"
    cost = (summary.input_tokens * price["input"] + summary.output_tokens * price["output"]) / 1_000_000
    return f"Estimated AI cost: ${cost:.4f} ({tokens}, {settings.model})"
