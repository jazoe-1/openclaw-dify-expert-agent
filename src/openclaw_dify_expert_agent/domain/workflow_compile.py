from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


LONG_TEXT_EXECUTION_AUTO = "auto"
LONG_TEXT_EXECUTION_DIRECT = "direct"
LONG_TEXT_EXECUTION_CHUNKED_REDUCE = "chunked_reduce"

KNOWLEDGE_QUERY_MODE_AUTO = "auto"
KNOWLEDGE_QUERY_MODE_SINGLE = "single_query"
KNOWLEDGE_QUERY_MODE_EXPANDED = "expanded_query"

COMPLEX_STABILITY_STANDARD = "standard"
COMPLEX_STABILITY_CERTIFIED = "stability_certified"


@dataclass(slots=True)
class WorkflowCompilePlan:
    blueprint_id: str
    build_strategy: str
    long_text_execution_mode: str = LONG_TEXT_EXECUTION_AUTO
    knowledge_query_mode: str = KNOWLEDGE_QUERY_MODE_AUTO
    complex_stability_mode: str = COMPLEX_STABILITY_STANDARD
    published_certification_required: bool = False
    notes: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "blueprint_id": self.blueprint_id,
            "build_strategy": self.build_strategy,
            "long_text_execution_mode": self.long_text_execution_mode,
            "knowledge_query_mode": self.knowledge_query_mode,
            "complex_stability_mode": self.complex_stability_mode,
            "published_certification_required": self.published_certification_required,
            "notes": self.notes,
            "metadata": self.metadata,
        }
