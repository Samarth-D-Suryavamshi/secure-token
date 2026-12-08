import os
from abc import ABC, abstractmethod
from typing import Any

import httpx


class ProviderAdapter(ABC):
    @abstractmethod
    def infer(self, prompt: str, model: str, timeout_seconds: float = 600.0) -> dict[str, Any]:
        raise NotImplementedError


class OpenAICompatibleAdapter(ProviderAdapter):
    def infer(self, prompt: str, model: str, timeout_seconds: float = 30.0) -> dict[str, Any]:
        base_url = os.getenv("OPENAI_API_BASE_URL", "https://api.openai.com/v1")
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        response = httpx.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": model, "messages": [{"role": "user", "content": prompt}]},
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        return response.json()


class AnthropicAdapter(ProviderAdapter):
    def infer(self, prompt: str, model: str, timeout_seconds: float = 30.0) -> dict[str, Any]:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not configured")
        base_url = os.getenv("ANTHROPIC_API_BASE_URL", "https://api.anthropic.com")
        response = httpx.post(
            f"{base_url.rstrip('/')}/v1/messages",
            headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
            json={"model": model, "max_tokens": 1024, "messages": [{"role": "user", "content": prompt}]},
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        return response.json()


class GeminiAdapter(ProviderAdapter):
    def infer(self, prompt: str, model: str, timeout_seconds: float = 30.0) -> dict[str, Any]:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        base_url = os.getenv(
            "GEMINI_API_BASE_URL",
            "https://generativelanguage.googleapis.com",
        )
        response = httpx.post(
            f"{base_url.rstrip('/')}/v1beta/models/{model}:generateContent",
            params={"key": api_key},
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        return response.json()


class OllamaAdapter(ProviderAdapter):
    def infer(self, prompt: str, model: str, timeout_seconds: float = 600.0) -> dict[str, Any]:
        base_url = os.getenv("OLLAMA_BASE_URL", os.getenv("LOCAL_PROVIDER_BASE_URL", "http://127.0.0.1:11434"))
        response = httpx.post(
            f"{base_url.rstrip('/')}/api/generate",
            json={"model": model, "prompt": prompt, "stream": False},
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        return response.json()


class VLLMAdapter(ProviderAdapter):
    def infer(self, prompt: str, model: str, timeout_seconds: float = 600.0) -> dict[str, Any]:
        base_url = os.getenv("VLLM_API_BASE_URL", "http://127.0.0.1:8000/v1")
        response = httpx.post(
            f"{base_url.rstrip('/')}/chat/completions",
            json={"model": model, "messages": [{"role": "user", "content": prompt}]},
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        return response.json()
