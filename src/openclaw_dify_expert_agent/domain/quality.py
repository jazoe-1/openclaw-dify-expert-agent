from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


QUALITY_EVALUATION_HEURISTIC = "heuristic"
QUALITY_EVALUATION_OPENCLAW = "openclaw"
QUALITY_EVALUATION_HYBRID = "heuristic+openclaw"

WORKFLOW_TUNING_HEURISTIC = "heuristic"
WORKFLOW_TUNING_OPENCLAW = "openclaw"
WORKFLOW_TUNING_HYBRID = "heuristic+openclaw"


@dataclass(slots=True)
class QualitySignal:
    name: str
    score: float
    weight: float
    passed: bool
    detail: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "score": self.score,
            "weight": self.weight,
            "passed": self.passed,
            "detail": self.detail,
            "metadata": self.metadata,
        }


@dataclass(slots=True)
class OpenClawQualityReview:
    used: bool = False
    review_status: str = "not_requested"
    score: float | None = None
    passed: bool | None = None
    summary: str = ""
    issues: list[str] = field(default_factory=list)
    recommended_actions: list[str] = field(default_factory=list)
    raw_text: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def to_mapping(self) -> dict[str, Any]:
        return {
            "used": self.used,
            "review_status": self.review_status,
            "score": self.score,
            "passed": self.passed,
            "summary": self.summary,
            "issues": self.issues,
            "recommended_actions": self.recommended_actions,
            "raw_text": self.raw_text,
            "metadata": self.metadata,
            "error": self.error,
        }


@dataclass(slots=True)
class QualityFailureAttribution:
    release_blocked: bool
    primary_category: str
    blocker_signals: list[str] = field(default_factory=list)
    blocker_details: list[str] = field(default_factory=list)
    review_status: str = "not_requested"
    review_gate_blocked: bool = False
    root_cause_summary: str = ""
    tuning_focus: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "release_blocked": self.release_blocked,
            "primary_category": self.primary_category,
            "blocker_signals": self.blocker_signals,
            "blocker_details": self.blocker_details,
            "review_status": self.review_status,
            "review_gate_blocked": self.review_gate_blocked,
            "root_cause_summary": self.root_cause_summary,
            "tuning_focus": self.tuning_focus,
            "metadata": self.metadata,
        }


@dataclass(slots=True)
class ExpertQualityEvaluation:
    score: float
    threshold: float
    passed: bool
    summary: str
    issues: list[str] = field(default_factory=list)
    recommended_actions: list[str] = field(default_factory=list)
    signals: list[QualitySignal] = field(default_factory=list)
    evaluation_source: str = QUALITY_EVALUATION_HEURISTIC
    output_excerpt: str = ""
    openclaw_review: OpenClawQualityReview | None = None
    failure_attribution: QualityFailureAttribution | None = None

    def to_mapping(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "threshold": self.threshold,
            "passed": self.passed,
            "summary": self.summary,
            "issues": self.issues,
            "recommended_actions": self.recommended_actions,
            "signals": [item.to_mapping() for item in self.signals],
            "evaluation_source": self.evaluation_source,
            "output_excerpt": self.output_excerpt,
            "openclaw_review": None if self.openclaw_review is None else self.openclaw_review.to_mapping(),
            "failure_attribution": (
                None if self.failure_attribution is None else self.failure_attribution.to_mapping()
            ),
        }


@dataclass(slots=True)
class WorkflowTuningPlan:
    strategy: str
    reason: str
    request_overrides: dict[str, Any] = field(default_factory=dict)
    target_blueprint_id: str | None = None
    planner_source: str = WORKFLOW_TUNING_HEURISTIC
    confidence: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "strategy": self.strategy,
            "reason": self.reason,
            "request_overrides": self.request_overrides,
            "target_blueprint_id": self.target_blueprint_id,
            "planner_source": self.planner_source,
            "confidence": self.confidence,
            "metadata": self.metadata,
        }


@dataclass(slots=True)
class WorkflowTuningAttempt:
    round_index: int
    strategy: str
    reason: str
    request_overrides: dict[str, Any] = field(default_factory=dict)
    target_blueprint_id: str | None = None
    planner_source: str = WORKFLOW_TUNING_HEURISTIC
    run_status: str | None = None
    run_error: str | None = None
    evaluation: ExpertQualityEvaluation | None = None

    def to_mapping(self) -> dict[str, Any]:
        return {
            "round_index": self.round_index,
            "strategy": self.strategy,
            "reason": self.reason,
            "request_overrides": self.request_overrides,
            "target_blueprint_id": self.target_blueprint_id,
            "planner_source": self.planner_source,
            "run_status": self.run_status,
            "run_error": self.run_error,
            "evaluation": None if self.evaluation is None else self.evaluation.to_mapping(),
        }
