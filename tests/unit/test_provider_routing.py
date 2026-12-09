import httpx
import pytest

from src.st_app import core_llm, provider_catalog, providers
from src.st_app.usage import response_text

KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "MISTRAL_AI_API_KEY", "MISTRAL_API_KEY", "ST_LLM_PROVIDER",
        "ST_LLM_FALLBACKS", "MISTRAL_MODEL")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


def test_default_chain_is_local_only():
    assert provider_catalog.provider_chain() == ["local"]
    assert core_llm.model_chain() == [core_llm.local_model_key()]


def test_chain_skips_providers_without_keys(monkeypatch):
    monkeypatch.setenv("ST_LLM_PROVIDER", "mistral")
    monkeypatch.setenv("ST_LLM_FALLBACKS", "anthropic, openai,local,bogus,mistral")
    monkeypatch.setenv("MISTRAL_AI_API_KEY", "k")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    monkeypatch.setenv("MISTRAL_MODEL", "mistral-small-latest")
    assert provider_catalog.provider_chain() == ["mistral", "anthropic", "openai", "local"]
    assert core_llm.model_chain() == ["mistral-small-latest", "gpt-5", core_llm.local_model_key()]


def test_status_never_exposes_keys(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-value")
    rows = provider_catalog.status()
    assert {r["provider"] for r in rows} == {"local", "anthropic", "openai", "mistral"}
    assert "secret-value" not in repr(rows)


def test_mistral_adapter_posts_openai_shaped_request(monkeypatch):
    seen = {}

    def fake_post(url, json, timeout, headers):
        seen.update(url=url, body=json, headers=headers)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}],
                                         "usage": {"prompt_tokens": 3, "completion_tokens": 1}},
                              request=httpx.Request("POST", url))

    monkeypatch.setenv("MISTRAL_AI_API_KEY", "k")
    monkeypatch.setattr(providers.httpx, "post", fake_post)
    payload = providers.ADAPTERS["mistral"]().infer("hi", "mistral-medium-latest", max_output_tokens=50,
                                                    response_schema={"type": "object"}, temperature=0.0)
    assert seen["url"] == "https://api.mistral.ai/v1/chat/completions"
    assert seen["headers"]["Authorization"] == "Bearer k"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert response_text("mistral", payload) == "{}"


def test_mistral_adapter_requires_key():
    with pytest.raises(RuntimeError, match="MISTRAL_AI_API_KEY"):
        providers.ADAPTERS["mistral"]().infer("hi", "m")
