"""Advisory insurance evaluation and deterministic policy gates."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx
from jsonschema import Draft202012Validator

SCHEMA_VERSION = "1.0.0"
MODEL = os.getenv("INSURANCE_LLM_MODEL", "qwen3:4b")
OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
CONFIDENCE_THRESHOLD = float(os.getenv("INSURANCE_CONFIDENCE_THRESHOLD", "0.70"))
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "evaluation_schema.json"
RULES_PATH = Path(__file__).resolve().parents[2] / "schemas" / "insurance_rules.md"
TAXONOMY_PATH = Path(__file__).resolve().parents[2] / "schemas" / "insurance_taxonomy.md"


class InvalidEvaluation(ValueError):
    def __init__(self, message: str, usage: dict[str, Any]):
        super().__init__(message)
        self.usage = usage


def load_schema() -> dict[str, Any]:
    with SCHEMA_PATH.open("r", encoding="utf-8") as schema_file:
        schema = json.load(schema_file)
    Draft202012Validator.check_schema(schema)
    return schema


def validate_evaluation(result: dict[str, Any], allowed_evidence: set[str]) -> None:
    schema = load_schema()
    Draft202012Validator(schema).validate(result)
    # The evaluator may cite only evidence IDs supplied by ST.
    for item in result.get("dimensions", []):
        if not set(item.get("evidence_refs", [])).issubset(allowed_evidence):
            raise ValueError("evaluation cited an unknown evidence reference")
    for item in result.get("requirement_assessment", {}).get("criteria", []):
        if not set(item.get("evidence_refs", [])).issubset(allowed_evidence):
            raise ValueError("evaluation cited an unknown evidence reference")
    for item in result.get("findings", []):
        if not set(item.get("evidence_refs", [])).issubset(allowed_evidence):
            raise ValueError("evaluation cited an unknown evidence reference")
    usage = result.get("usage_attribution", {})
    if not set(usage.get("affected_call_ids", [])).issubset(allowed_evidence):
        raise ValueError("evaluation attributed usage to an unknown model call")
    if not set(usage.get("source_refs", [])).issubset(allowed_evidence):
        raise ValueError("evaluation cited an unknown usage record")


def evaluation_prompt(claim: dict[str, Any], schema: dict[str, Any]) -> str:
    rules = RULES_PATH.read_text(encoding="utf-8")
    taxonomy = TAXONOMY_PATH.read_text(encoding="utf-8")
    return (
        "Assess this ST task insurance claim using only the provided evidence. "
        "Return one JSON object matching the schema exactly. You are advisory only: "
        "do not approve payment, calculate compensation, invent usage, or treat user assertions as verified. "
        "Use evidence IDs exactly as supplied; empty evidence_refs are allowed. Missing or conflicting evidence "
        "must result in manual review. In usage_attribution, list only model_call_id values that the supplied "
        "evidence shows caused this failure; never list every call by default.\nSCHEMA:\n"
        + json.dumps(schema, ensure_ascii=False)
        + "\nPOLICY EVALUATION RULES (ADVISORY ONLY):\n"
        + rules
        + "\nFAILURE TAXONOMY:\n"
        + taxonomy
        + "\nCLAIM AND VERIFIED ST CONTEXT:\n"
        + json.dumps(claim, ensure_ascii=False, default=str)
    )


async def evaluate_with_ollama(context: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    schema = load_schema()
    prompt = evaluation_prompt(context, schema)
    timeout = float(os.getenv("INSURANCE_LLM_TIMEOUT_SECONDS", "180"))
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            OLLAMA_URL.rstrip("/") + "/api/generate",
            json={
                "model": MODEL,
                "prompt": prompt,
                "stream": False,
                "format": schema,
                "options": {"temperature": 0},
            },
        )
        response.raise_for_status()
    response_body = response.json()
    total_duration = response_body.get("total_duration")
    usage = {
        "model_version": response_body.get("model") or MODEL,
        "input_tokens": response_body.get("prompt_eval_count"),
        "output_tokens": response_body.get("eval_count"),
        "latency_ms": int(total_duration / 1_000_000) if isinstance(total_duration, (int, float)) else None,
    }
    try:
        result = json.loads(response_body.get("response", "{}"))
    except (TypeError, json.JSONDecodeError) as exc:
        raise InvalidEvaluation("Qwen response was not valid JSON", usage) from exc
    if not isinstance(result, dict):
        raise InvalidEvaluation("Qwen returned a non-object evaluation", usage)
    try:
        validate_evaluation(result, set(context.get("evidence_ids", [])))
    except Exception as exc:
        raise InvalidEvaluation(f"Qwen output failed schema or evidence validation: {exc}", usage) from exc
    return result, usage


async def understand_requirement_with_ollama(request_text: str) -> dict[str, Any]:
    """Turn a raw task request into an editable, structured requirement document."""
    output_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "description": {"type": "string"},
            "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
            "assumptions": {"type": "array", "items": {"type": "string"}},
            "open_questions": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title", "description", "acceptance_criteria", "assumptions", "open_questions"],
        "additionalProperties": False,
    }
    prompt = (
        "Convert the user task into an editable requirement document. Preserve intent, do not invent facts, "
        "and make acceptance criteria observable and testable. Return only schema-conforming JSON.\nREQUEST:\n"
        + request_text
    )
    async with httpx.AsyncClient(timeout=float(os.getenv("INSURANCE_LLM_TIMEOUT_SECONDS", "180"))) as client:
        response = await client.post(OLLAMA_URL.rstrip("/") + "/api/generate", json={
            "model": MODEL, "prompt": prompt, "stream": False, "format": output_schema,
            "options": {"temperature": 0},
        })
        response.raise_for_status()
    body = response.json()
    result = json.loads(body.get("response", "{}"))
    if not isinstance(result, dict) or any(not isinstance(result.get(key), list) for key in ("acceptance_criteria", "assumptions", "open_questions")):
        raise ValueError("Qwen returned an invalid requirement document")
    result["model"] = body.get("model") or MODEL
    return result


async def respond_to_task_with_ollama(request_text: str) -> dict[str, Any]:
    """Generate the plain-text assistant message shown after a task prompt."""
    prompt = (
        "You are Secure Token, a software task copilot. Carry out the requested task in your response and return the "
        "concrete deliverable in plain text. For code requests, provide the actual code. For explanations, answer directly. "
        "Ask a concise clarification only when essential. Never claim that repository files were changed or tests were run "
        "unless a connected tool actually did that work.\nUSER REQUEST:\n" + request_text
    )
    async with httpx.AsyncClient(timeout=float(os.getenv("INSURANCE_LLM_TIMEOUT_SECONDS", "180"))) as client:
        response = await client.post(OLLAMA_URL.rstrip("/") + "/api/generate", json={
            "model": MODEL, "prompt": prompt, "stream": False,
            "options": {"temperature": 0.2},
        })
        response.raise_for_status()
    body = response.json()
    answer = body.get("response", "")
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Qwen returned an empty chat response")
    # Qwen3 can prepend private reasoning in non-JSON generation mode.
    import re
    answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()
    return {"response": answer, "model": body.get("model") or MODEL}


async def evaluate_task_with_ollama(requirement: dict[str, Any], manifest: dict[str, Any], tool_evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """Evaluate completion evidence against approved criteria; ambiguous criteria stay inconclusive."""
    output_schema = {
        "type": "object", "properties": {
            "results": {"type": "array", "items": {"type": "object", "properties": {
                "criterion_code": {"type": "string"},
                "status": {"type": "string", "enum": ["PASS", "FAIL", "CONFLICTING", "INCONCLUSIVE", "NOT_ASSESSED"]},
                "reason": {"type": "string"}, "evidence_paths": {"type": "array", "items": {"type": "string"}},
            }, "required": ["criterion_code", "status", "reason", "evidence_paths"], "additionalProperties": False}},
        }, "required": ["results"], "additionalProperties": False,
    }
    prompt = ("Evaluate each approved criterion from the supplied repository change manifest and recorded tool evidence. "
              "Do not infer tests passed from file names or hashes. Use INCONCLUSIVE when evidence does not prove behavior. "
              "Return one result per criterion.\nAPPROVED REQUIREMENT:\n" + json.dumps(requirement, ensure_ascii=False) +
              "\nPOST-SNAPSHOT CHANGE MANIFEST:\n" + json.dumps(manifest, ensure_ascii=False) +
              "\nRECORDED TOOL EVIDENCE:\n" + json.dumps(tool_evidence, ensure_ascii=False))
    async with httpx.AsyncClient(timeout=float(os.getenv("INSURANCE_LLM_TIMEOUT_SECONDS", "180"))) as client:
        response = await client.post(OLLAMA_URL.rstrip("/") + "/api/generate", json={
            "model": MODEL, "prompt": prompt, "stream": False, "format": output_schema,
            "options": {"temperature": 0},
        })
        response.raise_for_status()
    body = response.json()
    result = json.loads(body.get("response", "{}"))
    if not isinstance(result, dict) or not isinstance(result.get("results"), list):
        raise ValueError("Qwen returned an invalid task evaluation")
    result["model"] = body.get("model") or MODEL
    return result


def apply_advisory_gates(result: dict[str, Any], *, verified_usage: bool, eligible: bool) -> tuple[str, str]:
    """Return a backend-owned status and reason; model recommendation is never authority."""
    confidence = result.get("confidence")
    manual = bool(result.get("manual_review_required"))
    if manual or confidence is None or float(confidence) < CONFIDENCE_THRESHOLD:
        return "MANUAL_REVIEW", "Evidence or evaluator confidence requires human review."
    if result.get("evaluation_status") != "COMPLETED":
        return "MANUAL_REVIEW", "Evaluation did not complete with sufficient evidence."
    if not verified_usage:
        return "MANUAL_REVIEW", "Verified, attributable model usage is unavailable."
    if not eligible:
        return "REJECTED", "Task outcome is not eligible under the active simulated policy."
    return "APPROVED_PENDING_SETTLEMENT", "Advisory passed evidence gates; calculated settlement remains simulated."
