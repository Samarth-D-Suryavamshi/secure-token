import os

from .providers import OllamaAdapter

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


def generate_qwen_review(raw_request: str, repo_context: dict) -> str:
    """Invoke the configured local Qwen model via OllamaAdapter and return structured Markdown."""
    model = os.getenv("QWEN_MODEL", "qwen2.5-coder:7b")
    prompt = build_review_prompt(raw_request, repo_context)
    try:
        response = OllamaAdapter().infer(prompt=prompt, model=model, timeout_seconds=30.0)
    except Exception as exc:
        raise ReviewGenerationError(f"Qwen review generation failed: {exc}") from exc

    text = (response.get("response") or "").strip()
    if not text:
        raise ReviewGenerationError("Qwen returned an empty review response")
    return text
