import asyncio
import json

import httpx
import pytest

from src.st_app import insurance


def fake_ollama(monkeypatch, response_text):
    class Client:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, json=None):
            return httpx.Response(200, json={"response": response_text}, request=httpx.Request("POST", url))

    monkeypatch.setattr(insurance.httpx, "AsyncClient", Client)


def test_chat_response_with_only_private_reasoning_is_an_error(monkeypatch):
    fake_ollama(monkeypatch, "<think>hidden</think>")
    with pytest.raises(ValueError, match="empty chat response"):
        asyncio.run(insurance.respond_to_task_with_ollama("hi"))


def test_chat_response_strips_private_reasoning(monkeypatch):
    fake_ollama(monkeypatch, "<think>hidden</think> answer")
    assert asyncio.run(insurance.respond_to_task_with_ollama("hi"))["response"] == "answer"


def test_incomplete_project_document_is_rejected(monkeypatch):
    fake_ollama(monkeypatch, json.dumps({"documents": [{"document_type": "PRD"}]}))
    with pytest.raises(ValueError, match="invalid project documents"):
        asyncio.run(insurance.generate_project_documents_with_ollama({}))


@pytest.mark.parametrize(("result", "verified", "eligible", "expected"), [
    ({"confidence": 0.69, "evaluation_status": "COMPLETED"}, True, True, "MANUAL_REVIEW"),
    ({"confidence": 0.70, "evaluation_status": "PARTIAL"}, True, True, "MANUAL_REVIEW"),
    ({"confidence": 0.70, "evaluation_status": "COMPLETED"}, False, True, "MANUAL_REVIEW"),
    ({"confidence": 0.70, "evaluation_status": "COMPLETED"}, True, False, "REJECTED"),
    ({"confidence": 0.70, "evaluation_status": "COMPLETED"}, True, True, "APPROVED_PENDING_SETTLEMENT"),
])
def test_advisory_gates(result, verified, eligible, expected):
    assert insurance.apply_advisory_gates(result, verified_usage=verified, eligible=eligible)[0] == expected
