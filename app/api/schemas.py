"""Public API request and response schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

MAX_ASK_QUERY_LENGTH = 2000


class AskRequest(BaseModel):
    """Natural-language question (no team or credentials)."""

    query: str = Field(
        ...,
        max_length=MAX_ASK_QUERY_LENGTH,
        examples=["How many annual leave days are employees entitled to?"],
    )

    @field_validator("query")
    @classmethod
    def normalize_query(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("query must not be empty")
        return normalized


class AskCitationResponse(BaseModel):
    doc_id: str
    document_title: str
    section: str
    version: str


class AskResponse(BaseModel):
    answer: str = Field(
        examples=["Employees are entitled to 24 days of annual leave."],
    )
    citations: list[AskCitationResponse] = Field(default_factory=list)
    abstained: bool = Field(examples=[False])

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "answer": "Employees are entitled to 24 days of annual leave.",
                    "citations": [
                        {
                            "doc_id": "hr-leave-policy",
                            "document_title": "Leave Policy",
                            "section": "Annual Leave",
                            "version": "2.0",
                        },
                    ],
                    "abstained": False,
                },
                {
                    "answer": "I don't know",
                    "citations": [],
                    "abstained": True,
                },
            ],
        },
    }