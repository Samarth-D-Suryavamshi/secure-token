from .core_llm import GATEWAY, ensure_local_model_registered, local_model_key
from .gateway import CallRequest, GatewayError

REQUIRED_SECTIONS = [
    "Original User Request",
    "Explicit Requirements",
    "Repository-Derived Findings",
    "Model Recommendations",
    "Expected Outcomes",
    "Scope and Exclusions",
    "Constraints and Assumptions",
    "Proposed User Journey and Implementation Flow",
    "Measurable Acceptance Criteria",
    "Open Questions",
]


class ReviewGenerationError(RuntimeError):
    """Raised when Qwen fails to generate a valid requirements review."""


def build_review_prompt(raw_request: str, repo_context: dict) -> str:
    files_summary = "\n".join(
        f"### File: {item['path']}\n```\n{item['excerpt'][:1500]}\n```"
        for item in repo_context.get("extracted_files", [])[:20]
    )
    if not files_summary:
        files_summary = "(Repository has no readable source files.)"

    return (
        "You are Secure Token's requirements-engineering reviewer.\n"
        "Analyze the user request against the repository context below and produce a structured Markdown document.\n"
        "Include ONLY these exact H2 sections:\n"
        + "\n".join(f"- ## {section}" for section in REQUIRED_SECTIONS)
        + "\n\nRules:\n"
        "- Clearly label repository-derived findings.\n"
        "- Clearly label model recommendations and link them to file paths.\n"
        "- Do NOT generate PRD, Architecture, or SDD documents.\n"
        "- Do NOT include raw internal hashes.\n\n"
        f"User Request:\n{raw_request}\n\n"
        f"Repository Context (branch={repo_context.get('branch') or 'unknown'}):\n"
        f"{files_summary}\n"
    )


def generate_qwen_review(raw_request: str, repo_context: dict, *, project_id: str, task_id: str) -> str:
    """Generate the structured review with the configured local model, metered through ProviderGateway."""
    ensure_local_model_registered()
    request = CallRequest(project_id=project_id, task_id=task_id, stage="REQUIREMENT_ANALYSIS",
                          task_class="REQUIREMENT_ANALYSIS", call_role="REQUIREMENT_ANALYST",
                          prompt=build_review_prompt(raw_request, repo_context), max_output_tokens=8192,
                          timeout_seconds=600.0, prompt_template_version="repository-review/v1",
                          pinned_model_key=local_model_key(), validator=lambda text: bool(text.strip()))
    try:
        return GATEWAY.call(request).text.strip()
    except GatewayError as exc:
        raise ReviewGenerationError(f"Qwen review generation failed: {exc}") from exc
