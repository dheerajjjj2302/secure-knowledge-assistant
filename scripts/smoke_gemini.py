"""One-off local smoke test for Gemini (requires GEMINI_API_KEY in .env)."""

from app.config import clear_settings_cache, get_settings
from app.llm.answer_generator import generate_grounded_answer
from app.llm.gemini_provider import clear_gemini_provider, get_gemini_provider
from app.retrieval.models import EvidenceItem


def main() -> None:
    clear_settings_cache()
    clear_gemini_provider()
    settings = get_settings()
    if not settings.gemini_api_key:
        raise SystemExit("GEMINI_API_KEY is not set")

    provider = get_gemini_provider(settings)
    evidence = (
        EvidenceItem(
            chunk_id="hr-leave-policy::annual-leave::0000",
            doc_id="hr-leave-policy",
            title="Leave Policy",
            source_filename="hr_leave_policy_v2.md",
            version="2.0",
            team="hr",
            date="2026-01-15",
            section_title="Annual Leave",
            subsection_title=None,
            chunk_index=0,
            content="Full-time employees receive 24 days of paid annual leave per calendar year.",
            vector_distance=None,
            rerank_score=None,
        ),
    )
    question = "How many annual leave days are employees entitled to?"
    print("Model:", provider.model_name)
    response = generate_grounded_answer(question, evidence, provider=provider, settings=settings)
    print("abstained:", response.abstained)
    print("answer:", response.answer)
    print("citations:", len(response.citations))
    for citation in response.citations:
        print(" -", citation.doc_id, citation.section_title, f"v{citation.version}")


if __name__ == "__main__":
    main()