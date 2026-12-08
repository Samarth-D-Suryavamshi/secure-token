"""Advisory insurance evaluation and deterministic policy gates."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SCHEMA_VERSION = "1.0.0"
MODEL = os.getenv("INSURANCE_LLM_MODEL", "qwen3:4b")
OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
CONFIDENCE_THRESHOLD = float(os.getenv("INSURANCE_CONFIDENCE_THRESHOLD", "0.70"))
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "evaluation_schema.json"
REQUIREMENTS_REVIEW_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "requirements_review_schema.json"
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


def load_requirements_review_schema() -> dict[str, Any]:
    with REQUIREMENTS_REVIEW_SCHEMA_PATH.open("r", encoding="utf-8") as schema_file:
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


async def evaluate_with_ollama(context: dict[str, Any], *, ctx) -> tuple[dict[str, Any], dict[str, Any]]:
    """Legacy claim advisory evaluation (route retired, DEV-POOL-02); still metered through the gateway."""
    from .core_llm import generate

    schema = load_schema()
    try:
        result_call = await generate(ctx, stage="EVALUATION", task_class="EVALUATE",
                                     prompt=evaluation_prompt(context, schema), call_role="LEGACY_CLAIM_EVALUATOR",
                                     schema=schema, template_version="legacy-claim-evaluation/v1")
    except ValueError as exc:
        raise InvalidEvaluation(f"Qwen output failed schema validation: {exc}", {"model_version": MODEL}) from exc
    usage = {"model_version": result_call.model_key, "input_tokens": result_call.usage.get("input_tokens"),
             "output_tokens": result_call.usage.get("output_tokens"), "latency_ms": None,
             "model_call_id": result_call.model_call_id}
    result = json.loads(result_call.text)
    try:
        validate_evaluation(result, set(context.get("evidence_ids", [])))
    except Exception as exc:
        raise InvalidEvaluation(f"Qwen output failed schema or evidence validation: {exc}", usage) from exc
    return result, usage


# Core model helpers moved to core_llm (metered through ProviderGateway); re-exported for compatibility.
from .core_llm import (  # noqa: F401
    generate_project_documents_with_ollama,
    generate_requirements_review_with_ollama,
    respond_to_task_with_ollama,
    understand_requirement_with_ollama,
)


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
