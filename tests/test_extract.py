import json
from types import SimpleNamespace

import pytest

from gate.extract import clean, extract_all
from gate.privacy import TIN_PATTERN
from gate.prompts import load_prompt
from gate.providers import ProviderConfigError, ProviderError, ProviderResult, get_provider
from gate.providers.mock import MockProvider
from gate.schemas import SCHEMAS, field_names
from gate.settings import load_settings


def test_mock_fills_every_document_then_uses_cache(project, con):
    first = extract_all(project, con)
    assert (first.documents, first.from_cache, first.errors) == (58, 0, 0)
    assert con.execute("SELECT COUNT(*) FROM documents WHERE status='extracted'").fetchone()[0] == 58
    assert extract_all(project, con).from_cache == 58


def test_unreadable_field_is_null(project, con):
    extract_all(project, con)
    rows = con.execute("""SELECT f.value, f.confidence FROM extracted_fields f JOIN documents d USING (document_id)
                          WHERE d.vendor_id='V-S08' AND f.field_name='gl.exp'""").fetchall()
    assert [tuple(r) for r in rows] == [(None, 0.0)]


def test_no_full_tax_id_in_database_or_cache(project, con):
    extract_all(project, con)
    stored = "\n".join(str(tuple(r)) for t in ("extracted_fields", "extraction_runs", "audit_log")
                       for r in con.execute(f"SELECT * FROM {t}"))
    stored += "".join(p.read_text() for p in project.cache.glob("*.json"))
    tins = [c["documents"]["w9"]["truth"]["tin"] for c in json.loads(project.answer_key.read_text())["cases"]
            if c["documents"]["w9"]]
    assert len(tins) == 19
    assert not any(t in stored or t.replace("-", "") in stored for t in tins)


def test_leaky_ai_answer_is_masked():
    raw = {"tin_last4": {"value": "00-1234567", "confidence": 7, "source_page": 1, "source_text": "EIN 00-1234567"},
           "legal_name": {"value": "Acme 123-45-6789", "confidence": 0.9, "source_page": 1, "source_text": "x"}}
    result = clean("w9", ProviderResult(raw))
    assert result.fields["tin_last4"]["value"] == "4567" and result.fields["tin_last4"]["confidence"] == 1.0
    assert not TIN_PATTERN.search(json.dumps(result.fields))


def test_failures_are_retried_then_recorded_without_stopping(project, con):
    class Flaky(MockProvider):
        calls = 0

        def extract(self, document):
            if "S01" in document.file_path and document.doc_type == "coi":
                Flaky.calls += 1
                raise ProviderError("service down")
            return super().extract(document)

    summary = extract_all(project, con, Flaky(project), backoff=0)
    assert Flaky.calls == 3 and summary.errors == 1
    assert con.execute("SELECT COUNT(*) FROM documents WHERE status='extracted'").fetchone()[0] == 57


def test_file_changed_or_deleted_is_an_error(project, con):
    docs = con.execute("SELECT file_path FROM documents LIMIT 2").fetchall()
    (project.data / docs[0][0]).unlink()
    (project.data / docs[1][0]).write_bytes(b"tampered")
    assert extract_all(project, con).errors == 2


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_missing_key_stops_with_a_clear_message(project, provider):
    s = load_settings(project.root, provider=provider, openai_api_key="", anthropic_api_key="")
    with pytest.raises(ProviderConfigError, match="API_KEY is empty"):
        get_provider(s)


def fake_answer(doc_type):
    blank = {"value": None, "confidence": 1.0, "source_page": 1, "source_text": "x"}
    return SCHEMAS[doc_type].model_validate({n: blank for n in SCHEMAS[doc_type].model_fields})


def test_openai_request_shape(project, con, monkeypatch):
    """Checks the request we build and the answer we unpack, without calling OpenAI."""
    from gate.providers.base import DocumentInput
    provider = get_provider(load_settings(project.root, provider="openai", openai_api_key="k", openai_model="m"))
    sent = {}

    def parse(**kwargs):
        sent.update(kwargs)
        return SimpleNamespace(output_parsed=fake_answer("coi"), status="completed",
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    monkeypatch.setattr(provider._client.responses, "parse", parse)
    result = provider.extract(DocumentInput("coi", [b"png"], "some text", "documents/secret-name/coi.pdf"))
    assert set(result.fields) == set(field_names("coi")) and result.input_tokens == 10
    assert sent["input"][0]["content"][0]["image_url"].startswith("data:image/png;base64,")
    assert sent["store"] is False and "secret-name" not in str(sent)


@pytest.mark.parametrize("doc_type", SCHEMAS)
def test_schema_is_accepted_by_both_sdks(doc_type):
    from anthropic import transform_schema
    from openai.lib._pydantic import to_strict_json_schema
    strict = to_strict_json_schema(SCHEMAS[doc_type])
    assert set(strict["required"]) == set(SCHEMAS[doc_type].model_fields)
    assert transform_schema(SCHEMAS[doc_type])
    assert "Never infer" in load_prompt(doc_type)
