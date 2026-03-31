from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


WORKLOAD_SCALE_TINY = "tiny"
WORKLOAD_SCALE_SMALL = "small"
WORKLOAD_SCALE_MEDIUM = "medium"
WORKLOAD_SCALE_LARGE = "large"
WORKLOAD_SCALE_HUGE = "huge"

RISK_LEVEL_LOW = "low"
RISK_LEVEL_MEDIUM = "medium"
RISK_LEVEL_HIGH = "high"


@dataclass(slots=True)
class TaskFeasibilityProfile:
    objective_type: str = "generation"
    risk_level: str = "low"
    workload_scale: str = WORKLOAD_SCALE_SMALL
    estimated_request_tokens: int = 0
    estimated_source_tokens: int = 0
    estimated_total_tokens: int = 0
    direct_prompt_tokens: int = 0
    batch_size_hint: int = 1
    knowledge_source_attached: bool = False
    requires_chunking: bool = False
    requires_retrieval: bool = False
    requires_iteration: bool = False
    requires_external_service: bool = False
    requires_tooling: bool = False
    requires_grounding: bool = False
    requires_verification: bool = False
    requires_structured_output: bool = False
    requires_side_effect_execution: bool = False
    runtime_input_kinds: list[str] = field(default_factory=list)
    requires_multimodal_preprocessing: bool = False
    pure_llm_path_allowed: bool = True
    small_model_direct_answer_allowed: bool = True
    safe_direct_model_profile: str = "small_text"
    recommended_build_strategies: list[str] = field(default_factory=list)
    forbidden_build_strategies: list[str] = field(default_factory=list)
    intent_markers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    reasoning: list[str] = field(default_factory=list)
    strategy_signature: str = ""

    def to_mapping(self) -> dict[str, Any]:
        return {
            "objective_type": self.objective_type,
            "risk_level": self.risk_level,
            "workload_scale": self.workload_scale,
            "estimated_request_tokens": self.estimated_request_tokens,
            "estimated_source_tokens": self.estimated_source_tokens,
            "estimated_total_tokens": self.estimated_total_tokens,
            "direct_prompt_tokens": self.direct_prompt_tokens,
            "batch_size_hint": self.batch_size_hint,
            "knowledge_source_attached": self.knowledge_source_attached,
            "requires_chunking": self.requires_chunking,
            "requires_retrieval": self.requires_retrieval,
            "requires_iteration": self.requires_iteration,
            "requires_external_service": self.requires_external_service,
            "requires_tooling": self.requires_tooling,
            "requires_grounding": self.requires_grounding,
            "requires_verification": self.requires_verification,
            "requires_structured_output": self.requires_structured_output,
            "requires_side_effect_execution": self.requires_side_effect_execution,
            "runtime_input_kinds": self.runtime_input_kinds,
            "requires_multimodal_preprocessing": self.requires_multimodal_preprocessing,
            "pure_llm_path_allowed": self.pure_llm_path_allowed,
            "small_model_direct_answer_allowed": self.small_model_direct_answer_allowed,
            "safe_direct_model_profile": self.safe_direct_model_profile,
            "recommended_build_strategies": self.recommended_build_strategies,
            "forbidden_build_strategies": self.forbidden_build_strategies,
            "intent_markers": self.intent_markers,
            "warnings": self.warnings,
            "reasoning": self.reasoning,
            "strategy_signature": self.strategy_signature,
        }

    def summary_text(self) -> str:
        parts = [
            f"目标={self.objective_type}",
            f"风险={self.risk_level}",
            f"规模={self.workload_scale}",
            f"请求约{self.estimated_request_tokens} tokens",
            f"源数据约{self.estimated_source_tokens} tokens",
        ]
        flags: list[str] = []
        if self.requires_retrieval:
            flags.append("retrieval")
        if self.requires_chunking:
            flags.append("chunking")
        if self.requires_iteration:
            flags.append("iteration")
        if self.requires_external_service:
            flags.append("external-service")
        if self.requires_tooling:
            flags.append("tool")
        if self.requires_grounding:
            flags.append("grounding")
        if self.requires_verification:
            flags.append("verification")
        if self.requires_structured_output:
            flags.append("structured-output")
        if self.requires_side_effect_execution:
            flags.append("actuation")
        if self.requires_multimodal_preprocessing:
            flags.append("multimodal-preprocess")
        if flags:
            parts.append("策略=" + ",".join(flags))
        if not self.pure_llm_path_allowed:
            parts.append("禁止纯LLM直答")
        if not self.small_model_direct_answer_allowed:
            parts.append("禁止直接把整份输入塞给小模型")
        return "；".join(parts)

    def critical_tags(self) -> list[str]:
        tags = [f"scale:{self.workload_scale}"]
        if self.requires_retrieval:
            tags.append("retrieval-required")
        if self.requires_chunking:
            tags.append("chunking-required")
        if self.requires_iteration:
            tags.append("iteration-required")
        if self.requires_external_service:
            tags.append("external-service-required")
        if self.requires_tooling:
            tags.append("tool-required")
        if self.requires_grounding:
            tags.append("grounding-required")
        if self.requires_verification:
            tags.append("verification-required")
        if self.requires_structured_output:
            tags.append("structured-output-required")
        if self.requires_side_effect_execution:
            tags.append("actuation-required")
        if self.requires_multimodal_preprocessing:
            tags.append("multimodal-preprocess-required")
        for item in self.runtime_input_kinds:
            normalized = str(item).strip()
            if normalized:
                tags.append(f"input:{normalized}")
        return tags


@dataclass(slots=True)
class TaskContractInference:
    objective_type: str | None = None
    risk_level: str | None = None
    workload_scale: str | None = None
    batch_size_hint: int | None = None
    requires_chunking: bool | None = None
    requires_retrieval: bool | None = None
    requires_iteration: bool | None = None
    requires_external_service: bool | None = None
    requires_tooling: bool | None = None
    requires_grounding: bool | None = None
    requires_verification: bool | None = None
    requires_structured_output: bool | None = None
    requires_side_effect_execution: bool | None = None
    requires_multimodal_preprocessing: bool | None = None
    pure_llm_path_allowed: bool | None = None
    small_model_direct_answer_allowed: bool | None = None
    safe_direct_model_profile: str | None = None
    recommended_build_strategies: list[str] = field(default_factory=list)
    forbidden_build_strategies: list[str] = field(default_factory=list)
    intent_markers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    reasoning: list[str] = field(default_factory=list)
    summary: str = ""
    confidence: float = 0.0

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "TaskContractInference":
        def _normalize_bool(value: Any) -> bool | None:
            return value if isinstance(value, bool) else None

        def _normalize_list(value: Any) -> list[str]:
            if not isinstance(value, list):
                return []
            return [str(item).strip() for item in value if str(item).strip()]

        batch_size_hint = payload.get("batch_size_hint")
        try:
            normalized_batch_size = int(batch_size_hint) if batch_size_hint is not None else None
        except (TypeError, ValueError):
            normalized_batch_size = None

        confidence = payload.get("confidence", 0.0)
        try:
            normalized_confidence = float(confidence)
        except (TypeError, ValueError):
            normalized_confidence = 0.0

        return cls(
            objective_type=(str(payload.get("objective_type") or "").strip() or None),
            risk_level=(str(payload.get("risk_level") or "").strip() or None),
            workload_scale=(str(payload.get("workload_scale") or "").strip() or None),
            batch_size_hint=normalized_batch_size,
            requires_chunking=_normalize_bool(payload.get("requires_chunking")),
            requires_retrieval=_normalize_bool(payload.get("requires_retrieval")),
            requires_iteration=_normalize_bool(payload.get("requires_iteration")),
            requires_external_service=_normalize_bool(payload.get("requires_external_service")),
            requires_tooling=_normalize_bool(payload.get("requires_tooling")),
            requires_grounding=_normalize_bool(payload.get("requires_grounding")),
            requires_verification=_normalize_bool(payload.get("requires_verification")),
            requires_structured_output=_normalize_bool(payload.get("requires_structured_output")),
            requires_side_effect_execution=_normalize_bool(payload.get("requires_side_effect_execution")),
            requires_multimodal_preprocessing=_normalize_bool(payload.get("requires_multimodal_preprocessing")),
            pure_llm_path_allowed=_normalize_bool(payload.get("pure_llm_path_allowed")),
            small_model_direct_answer_allowed=_normalize_bool(payload.get("small_model_direct_answer_allowed")),
            safe_direct_model_profile=(str(payload.get("safe_direct_model_profile") or "").strip() or None),
            recommended_build_strategies=_normalize_list(payload.get("recommended_build_strategies")),
            forbidden_build_strategies=_normalize_list(payload.get("forbidden_build_strategies")),
            intent_markers=_normalize_list(payload.get("intent_markers")),
            warnings=_normalize_list(payload.get("warnings")),
            reasoning=_normalize_list(payload.get("reasoning")),
            summary=str(payload.get("summary") or "").strip(),
            confidence=max(0.0, min(1.0, normalized_confidence)),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "objective_type": self.objective_type,
            "risk_level": self.risk_level,
            "workload_scale": self.workload_scale,
            "batch_size_hint": self.batch_size_hint,
            "requires_chunking": self.requires_chunking,
            "requires_retrieval": self.requires_retrieval,
            "requires_iteration": self.requires_iteration,
            "requires_external_service": self.requires_external_service,
            "requires_tooling": self.requires_tooling,
            "requires_grounding": self.requires_grounding,
            "requires_verification": self.requires_verification,
            "requires_structured_output": self.requires_structured_output,
            "requires_side_effect_execution": self.requires_side_effect_execution,
            "requires_multimodal_preprocessing": self.requires_multimodal_preprocessing,
            "pure_llm_path_allowed": self.pure_llm_path_allowed,
            "small_model_direct_answer_allowed": self.small_model_direct_answer_allowed,
            "safe_direct_model_profile": self.safe_direct_model_profile,
            "recommended_build_strategies": self.recommended_build_strategies,
            "forbidden_build_strategies": self.forbidden_build_strategies,
            "intent_markers": self.intent_markers,
            "warnings": self.warnings,
            "reasoning": self.reasoning,
            "summary": self.summary,
            "confidence": self.confidence,
        }


@dataclass(slots=True)
class BlueprintCapabilityContract:
    blueprint_id: str
    supported_workload_scales: list[str] = field(default_factory=list)
    max_direct_prompt_tokens: int = 4096
    handles_large_inputs_via_retrieval: bool = False
    handles_large_inputs_via_iteration: bool = False
    handles_external_service: bool = False
    handles_tooling: bool = False
    supports_grounding: bool = False
    supports_verification: bool = False
    supports_structured_output: bool = False
    supports_side_effect_execution: bool = False
    preferred_model_profile: str = "small_text"
    upgrade_tracks: list[str] = field(default_factory=list)
    auto_upgrade_rank: int = 0
    fallback_blueprint_ids: list[str] = field(default_factory=list)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "blueprint_id": self.blueprint_id,
            "supported_workload_scales": self.supported_workload_scales,
            "max_direct_prompt_tokens": self.max_direct_prompt_tokens,
            "handles_large_inputs_via_retrieval": self.handles_large_inputs_via_retrieval,
            "handles_large_inputs_via_iteration": self.handles_large_inputs_via_iteration,
            "handles_external_service": self.handles_external_service,
            "handles_tooling": self.handles_tooling,
            "supports_grounding": self.supports_grounding,
            "supports_verification": self.supports_verification,
            "supports_structured_output": self.supports_structured_output,
            "supports_side_effect_execution": self.supports_side_effect_execution,
            "preferred_model_profile": self.preferred_model_profile,
            "upgrade_tracks": self.upgrade_tracks,
            "auto_upgrade_rank": self.auto_upgrade_rank,
            "fallback_blueprint_ids": self.fallback_blueprint_ids,
        }


@dataclass(slots=True)
class WeakExecutionContract:
    objective_requirements: list[str] = field(default_factory=list)
    runtime_constraints: list[str] = field(default_factory=list)
    reuse_requirements: list[str] = field(default_factory=list)
    evaluation_focus: list[str] = field(default_factory=list)
    supported_file_kinds: list[str] = field(default_factory=list)
    preferred_tool_kinds: list[str] = field(default_factory=list)
    summary: str = ""

    def to_mapping(self) -> dict[str, Any]:
        return {
            "objective_requirements": self.objective_requirements,
            "runtime_constraints": self.runtime_constraints,
            "reuse_requirements": self.reuse_requirements,
            "evaluation_focus": self.evaluation_focus,
            "supported_file_kinds": self.supported_file_kinds,
            "preferred_tool_kinds": self.preferred_tool_kinds,
            "summary": self.summary,
        }
