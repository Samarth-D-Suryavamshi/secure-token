
import subprocess

import pytest

from src.st_app.providers import OllamaAdapter, OpenAICompatibleAdapter
from src.st_app.sandbox import run_sandbox
from src.st_app.services import (
    canonical_requirement_hash,
    fixed_route,
    normalize_usage,
    snapshot_directory,
)


def test_requirement_hash_is_canonical():
    first = canonical_requirement_hash(
        "Title", "Description", "M", {"b": 2, "a": 1}, ["fact"], [{"criterion_code": "AC-1"}]
    )
    second = canonical_requirement_hash(
        "Title", "Description", "M", {"a": 1, "b": 2}, ["fact"], [{"criterion_code": "AC-1"}]
    )
    assert first == second
    assert len(first) == 64


def test_anthropic_usage_is_inclusive_without_double_counting():
    result = normalize_usage(
        "anthropic",
        {"input_tokens": 100, "cache_read_input_tokens": 30, "cache_creation_input_tokens": 20, "output_tokens": 50},
    )
    assert result["input_tokens"] == 150
    assert result["output_tokens"] == 50
    assert result["total_tokens"] == 200


def test_openai_usage_does_not_add_cached_subset():
    result = normalize_usage("openai", {"prompt_tokens": 200, "completion_tokens": 40})
    assert result["input_tokens"] == 200
    assert result["output_tokens"] == 40


def test_missing_usage_remains_null():
    result = normalize_usage("gemini", {})
    assert result["usage_status"] == "NOT_REPORTED"
    assert result["input_tokens"] is None
    assert result["output_tokens"] is None
    assert result["total_tokens"] is None


def test_unconfigured_provider_fails_explicitly(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        OpenAICompatibleAdapter().infer("prompt", "model")


def test_ollama_provider_posts_to_local_endpoint(monkeypatch):
    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": "ok"}

    def fake_post(url, json, timeout):
        assert "/api/generate" in url
        assert json["model"] == "qwen"
        return Response()

    monkeypatch.setattr("src.st_app.providers.httpx.post", fake_post)
    monkeypatch.setenv("LOCAL_PROVIDER_BASE_URL", "http://127.0.0.1:11434")
    result = OllamaAdapter().infer("hello", "qwen")
    assert result["response"] == "ok"


def test_sandbox_records_restricted_process_fallback(monkeypatch, tmp_path):
    class Completed:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(command, **kwargs):
        if command == ["docker", "info"]:
            raise FileNotFoundError
        return Completed()

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = run_sandbox(["python", "-V"], tmp_path)
    assert result["isolation_level"] == "RESTRICTED_PROCESS"


def test_fixed_route_supports_experimental_cost_policy():
    result = fixed_route("cost_transfer", {"prefer_local": True})
    assert result["experimental"] is True
    assert result["provider_id"] == "ollama"
    assert result["model_id"] == "local/qwen"


def test_snapshot_directory_hashes_and_redacts(tmp_path):
    (tmp_path / "source.py").write_text("api_key = 'not-real'", encoding="utf-8")
    root_hash, items = snapshot_directory(tmp_path, "project-1")
    assert len(root_hash) == 64
    assert items[0]["path"] == "source.py"
    assert len(items[0]["sha256"]) == 64
