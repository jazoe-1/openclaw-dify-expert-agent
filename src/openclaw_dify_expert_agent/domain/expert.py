from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.quality import ExpertQualityEvaluation, WorkflowTuningAttempt
from openclaw_dify_expert_agent.domain.runtime_inputs import RuntimeFileReference, WorkflowInputContract
from openclaw_dify_expert_agent.domain.task_execution import TaskExecutionPlan, TaskExecutionRun
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


TASK_ROUTE_REUSE_PUBLISHED = "reuse_published_workflow"
TASK_ROUTE_BUILD_BLUEPRINT = "build_from_blueprint"
TASK_ROUTE_MISSING_INPUTS = "missing_inputs"
TASK_ROUTE_NO_MATCH = "no_match"

MODEL_PROFILE_DEFAULT = "default"
MODEL_PROFILE_SMALL_TEXT = "small_text"
MODEL_PROFILE_BALANCED_TEXT = "balanced_text"

ROUTE_PLANNING_HEURISTIC = "heuristic"
ROUTE_PLANNING_OPENCLAW = "openclaw"
ROUTE_PLANNING_HYBRID = "hybrid"


@dataclass(slots=True)
class ExplorationStrategyPlan:
    summary: str = ""
    task_type: str = ""
    objective_type: str = ""
    preferred_blueprint_id: str | None = None
    preferred_build_strategy: str | None = None
    should_reuse_existing: bool = True
    required_inputs: list[str] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)
    intent_tags: list[str] = field(default_factory=list)
    strategy_hints: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    recommended_model_profile: str | None = None
    confidence: float = 0.0

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> ExplorationStrategyPlan:
        preferred_blueprint_id = payload.get("preferred_blueprint_id")
        preferred_build_strategy = payload.get("preferred_build_strategy")
        recommended_model_profile = payload.get("recommended_model_profile")
        confidence = payload.get("confidence", 0.0)
        try:
            normalized_confidence = float(confidence)
        except (TypeError, ValueError):
            normalized_confidence = 0.0
        return cls(
            summary=str(payload.get("summary") or "").strip(),
            task_type=str(payload.get("task_type") or "").strip(),
            objective_type=str(payload.get("objective_type") or "").strip(),
            preferred_blueprint_id=(
                str(preferred_blueprint_id).strip() if preferred_blueprint_id is not None else None
            )
            or None,
            preferred_build_strategy=(
                str(preferred_build_strategy).strip() if preferred_build_strategy is not None else None
            )
            or None,
            should_reuse_existing=bool(payload.get("should_reuse_existing", True)),
            required_inputs=[str(item).strip() for item in payload.get("required_inputs") or [] if str(item).strip()],
            required_capabilities=[
                str(item).strip() for item in payload.get("required_capabilities") or [] if str(item).strip()
            ],
            intent_tags=[str(item).strip() for item in payload.get("intent_tags") or [] if str(item).strip()],
            strategy_hints=[str(item).strip() for item in payload.get("strategy_hints") or [] if str(item).strip()],
            risks=[str(item).strip() for item in payload.get("risks") or [] if str(item).strip()],
            recommended_model_profile=(
                str(recommended_model_profile).strip() if recommended_model_profile is not None else None
            )
            or None,
            confidence=max(0.0, min(1.0, normalized_confidence)),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "task_type": self.task_type,
            "objective_type": self.objective_type,
            "preferred_blueprint_id": self.preferred_blueprint_id,
            "preferred_build_strategy": self.preferred_build_strategy,
            "should_reuse_existing": self.should_reuse_existing,
            "required_inputs": self.required_inputs,
            "required_capabilities": self.required_capabilities,
            "intent_tags": self.intent_tags,
            "strategy_hints": self.strategy_hints,
            "risks": self.risks,
            "recommended_model_profile": self.recommended_model_profile,
            "confidence": self.confidence,
        }


@dataclass(slots=True)
class CapabilityBlueprint:
    blueprint_id: str
    title: str
    summary: str
    scenario: str
    build_strategy: str
    route_keywords: list[str] = field(default_factory=list)
    required_inputs: list[str] = field(default_factory=list)
    optional_inputs: list[str] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)
    node_types: list[str] = field(default_factory=list)
    default_validation_query: str = ""
    publish_by_default: bool = True
    prefer_small_model: bool = True

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> CapabilityBlueprint:
        return cls(
            blueprint_id=str(payload.get("blueprint_id") or "").strip(),
            title=str(payload.get("title") or "").strip(),
            summary=str(payload.get("summary") or "").strip(),
            scenario=str(payload.get("scenario") or "").strip(),
            build_strategy=str(payload.get("build_strategy") or "").strip(),
            route_keywords=[str(item).strip() for item in payload.get("route_keywords") or [] if str(item).strip()],
            required_inputs=[str(item).strip() for item in payload.get("required_inputs") or [] if str(item).strip()],
            optional_inputs=[str(item).strip() for item in payload.get("optional_inputs") or [] if str(item).strip()],
            required_capabilities=[
                str(item).strip() for item in payload.get("required_capabilities") or [] if str(item).strip()
            ],
            node_types=[str(item).strip() for item in payload.get("node_types") or [] if str(item).strip()],
            default_validation_query=str(payload.get("default_validation_query") or "").strip(),
            publish_by_default=bool(payload.get("publish_by_default", True)),
            prefer_small_model=bool(payload.get("prefer_small_model", True)),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "blueprint_id": self.blueprint_id,
            "title": self.title,
            "summary": self.summary,
            "scenario": self.scenario,
            "build_strategy": self.build_strategy,
            "route_keywords": self.route_keywords,
            "required_inputs": self.required_inputs,
            "optional_inputs": self.optional_inputs,
            "required_capabilities": self.required_capabilities,
            "node_types": self.node_types,
            "default_validation_query": self.default_validation_query,
            "publish_by_default": self.publish_by_default,
            "prefer_small_model": self.prefer_small_model,
        }


@dataclass(slots=True)
class WorkflowArtifactRecord:
    record_id: str
    blueprint_id: str
    scenario: str
    app_id: str
    app_name: str
    mode: str
    validation_query: str
    description: str = ""
    capabilities: list[str] = field(default_factory=list)
    route_keywords: list[str] = field(default_factory=list)
    node_types: list[str] = field(default_factory=list)
    bound_dataset_ids: list[str] = field(default_factory=list)
    bound_tool_ids: list[str] = field(default_factory=list)
    external_service_urls: list[str] = field(default_factory=list)
    published: bool = False
    published_at: int | str | None = None
    published_certified: bool | None = None
    published_certified_at: int | str | None = None
    published_certification_error: str | None = None
    created_at: str = ""
    updated_at: str = ""
    last_run_status: str | None = None
    last_run_source: str | None = None
    last_run_outputs_preview: str = ""
    last_quality_score: float | None = None
    last_quality_gate_passed: bool | None = None
    last_quality_summary: str = ""
    last_quality_checked_at: str = ""
    preferred_language: str = "zh-CN"
    recommended_model_profile: str = MODEL_PROFILE_SMALL_TEXT
    reuse_count: int = 0
    planning_source: str = ROUTE_PLANNING_HEURISTIC
    planning_summary: str = ""
    intent_tags: list[str] = field(default_factory=list)
    strategy_hints: list[str] = field(default_factory=list)
    feasibility_signature: str = ""
    feasibility_tags: list[str] = field(default_factory=list)
    execution_contract_summary: str = ""
    lifecycle_status: str = "active"
    lifecycle_reason: str = ""
    lifecycle_checked_at: str = ""
    lifecycle_tags: list[str] = field(default_factory=list)
    input_contract: WorkflowInputContract = field(default_factory=WorkflowInputContract)

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> WorkflowArtifactRecord:
        return cls(
            record_id=str(payload.get("record_id") or "").strip(),
            blueprint_id=str(payload.get("blueprint_id") or "").strip(),
            scenario=str(payload.get("scenario") or "").strip(),
            app_id=str(payload.get("app_id") or "").strip(),
            app_name=str(payload.get("app_name") or "").strip(),
            mode=str(payload.get("mode") or "workflow").strip() or "workflow",
            validation_query=str(payload.get("validation_query") or "").strip(),
            description=str(payload.get("description") or "").strip(),
            capabilities=[str(item).strip() for item in payload.get("capabilities") or [] if str(item).strip()],
            route_keywords=[str(item).strip() for item in payload.get("route_keywords") or [] if str(item).strip()],
            node_types=[str(item).strip() for item in payload.get("node_types") or [] if str(item).strip()],
            bound_dataset_ids=[
                str(item).strip() for item in payload.get("bound_dataset_ids") or [] if str(item).strip()
            ],
            bound_tool_ids=[str(item).strip() for item in payload.get("bound_tool_ids") or [] if str(item).strip()],
            external_service_urls=[
                str(item).strip() for item in payload.get("external_service_urls") or [] if str(item).strip()
            ],
            published=bool(payload.get("published", False)),
            published_at=payload.get("published_at"),
            published_certified=(
                bool(payload["published_certified"]) if payload.get("published_certified") is not None else None
            ),
            published_certified_at=payload.get("published_certified_at"),
            published_certification_error=(
                str(payload["published_certification_error"]).strip()
                if payload.get("published_certification_error")
                else None
            ),
            created_at=str(payload.get("created_at") or "").strip(),
            updated_at=str(payload.get("updated_at") or "").strip(),
            last_run_status=(str(payload["last_run_status"]).strip() if payload.get("last_run_status") else None),
            last_run_source=(str(payload["last_run_source"]).strip() if payload.get("last_run_source") else None),
            last_run_outputs_preview=str(payload.get("last_run_outputs_preview") or "").strip(),
            last_quality_score=(
                float(payload["last_quality_score"]) if payload.get("last_quality_score") is not None else None
            ),
            last_quality_gate_passed=(
                bool(payload["last_quality_gate_passed"]) if payload.get("last_quality_gate_passed") is not None else None
            ),
            last_quality_summary=str(payload.get("last_quality_summary") or "").strip(),
            last_quality_checked_at=str(payload.get("last_quality_checked_at") or "").strip(),
            preferred_language=str(payload.get("preferred_language") or "zh-CN").strip() or "zh-CN",
            recommended_model_profile=(
                str(payload.get("recommended_model_profile") or MODEL_PROFILE_SMALL_TEXT).strip()
                or MODEL_PROFILE_SMALL_TEXT
            ),
            reuse_count=int(payload.get("reuse_count") or 0),
            planning_source=(
                str(payload.get("planning_source") or ROUTE_PLANNING_HEURISTIC).strip()
                or ROUTE_PLANNING_HEURISTIC
            ),
            planning_summary=str(payload.get("planning_summary") or "").strip(),
            intent_tags=[str(item).strip() for item in payload.get("intent_tags") or [] if str(item).strip()],
            strategy_hints=[str(item).strip() for item in payload.get("strategy_hints") or [] if str(item).strip()],
            feasibility_signature=str(payload.get("feasibility_signature") or "").strip(),
            feasibility_tags=[
                str(item).strip() for item in payload.get("feasibility_tags") or [] if str(item).strip()
            ],
            execution_contract_summary=str(payload.get("execution_contract_summary") or "").strip(),
            lifecycle_status=str(payload.get("lifecycle_status") or "active").strip() or "active",
            lifecycle_reason=str(payload.get("lifecycle_reason") or "").strip(),
            lifecycle_checked_at=str(payload.get("lifecycle_checked_at") or "").strip(),
            lifecycle_tags=[
                str(item).strip() for item in payload.get("lifecycle_tags") or [] if str(item).strip()
            ],
            input_contract=WorkflowInputContract.from_mapping(payload.get("input_contract")),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "blueprint_id": self.blueprint_id,
            "scenario": self.scenario,
            "app_id": self.app_id,
            "app_name": self.app_name,
            "mode": self.mode,
            "validation_query": self.validation_query,
            "description": self.description,
            "capabilities": self.capabilities,
            "route_keywords": self.route_keywords,
            "node_types": self.node_types,
            "bound_dataset_ids": self.bound_dataset_ids,
            "bound_tool_ids": self.bound_tool_ids,
            "external_service_urls": self.external_service_urls,
            "published": self.published,
            "published_at": self.published_at,
            "published_certified": self.published_certified,
            "published_certified_at": self.published_certified_at,
            "published_certification_error": self.published_certification_error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_run_status": self.last_run_status,
            "last_run_source": self.last_run_source,
            "last_run_outputs_preview": self.last_run_outputs_preview,
            "last_quality_score": self.last_quality_score,
            "last_quality_gate_passed": self.last_quality_gate_passed,
            "last_quality_summary": self.last_quality_summary,
            "last_quality_checked_at": self.last_quality_checked_at,
            "preferred_language": self.preferred_language,
            "recommended_model_profile": self.recommended_model_profile,
            "reuse_count": self.reuse_count,
            "planning_source": self.planning_source,
            "planning_summary": self.planning_summary,
            "intent_tags": self.intent_tags,
            "strategy_hints": self.strategy_hints,
            "feasibility_signature": self.feasibility_signature,
            "feasibility_tags": self.feasibility_tags,
            "execution_contract_summary": self.execution_contract_summary,
            "lifecycle_status": self.lifecycle_status,
            "lifecycle_reason": self.lifecycle_reason,
            "lifecycle_checked_at": self.lifecycle_checked_at,
            "lifecycle_tags": self.lifecycle_tags,
            "input_contract": self.input_contract.to_mapping(),
        }


@dataclass(slots=True)
class ExplorationMemory:
    generated_at: str
    dify_base_url: str
    tools_by_kind: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    datasource_plugins: list[dict[str, Any]] = field(default_factory=list)
    datasets: list[dict[str, Any]] = field(default_factory=list)
    block_types: list[str] = field(default_factory=list)
    block_catalog_source: str = "fallback_catalog"
    block_snapshot_index_path: str | None = None
    probe_summaries: list[dict[str, Any]] = field(default_factory=list)
    capability_surface: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> ExplorationMemory:
        return cls(
            generated_at=str(payload.get("generated_at") or "").strip(),
            dify_base_url=str(payload.get("dify_base_url") or "").strip(),
            tools_by_kind=dict(payload.get("tools_by_kind") or {}),
            datasource_plugins=list(payload.get("datasource_plugins") or []),
            datasets=list(payload.get("datasets") or []),
            block_types=[str(item).strip() for item in payload.get("block_types") or [] if str(item).strip()],
            block_catalog_source=str(payload.get("block_catalog_source") or "fallback_catalog").strip()
            or "fallback_catalog",
            block_snapshot_index_path=(
                str(payload["block_snapshot_index_path"]).strip() if payload.get("block_snapshot_index_path") else None
            ),
            probe_summaries=list(payload.get("probe_summaries") or []),
            capability_surface=dict(payload.get("capability_surface") or {}),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "dify_base_url": self.dify_base_url,
            "tools_by_kind": self.tools_by_kind,
            "datasource_plugins": self.datasource_plugins,
            "datasets": self.datasets,
            "block_types": self.block_types,
            "block_catalog_source": self.block_catalog_source,
            "block_snapshot_index_path": self.block_snapshot_index_path,
            "probe_summaries": self.probe_summaries,
            "capability_surface": self.capability_surface,
        }


@dataclass(slots=True)
class TaskRouteDecision:
    action: str
    reason: str
    blueprint_id: str | None = None
    artifact_record_id: str | None = None
    missing_inputs: list[str] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)
    recommended_model_profile: str = MODEL_PROFILE_SMALL_TEXT
    confidence: float = 0.0
    planning_source: str = ROUTE_PLANNING_HEURISTIC
    planning_summary: str = ""
    intent_tags: list[str] = field(default_factory=list)
    strategy_hints: list[str] = field(default_factory=list)
    feasibility_profile: TaskFeasibilityProfile | None = None
    feasibility_summary: str = ""
    feasibility_warnings: list[str] = field(default_factory=list)
    execution_contract_summary: str = ""
    task_execution_plan: TaskExecutionPlan | None = None


@dataclass(slots=True)
class ExpertExecutionTrace:
    execution_mode: str
    initial_action: str
    final_action: str
    initial_blueprint_id: str | None = None
    final_blueprint_id: str | None = None
    blueprint_lineage: list[str] = field(default_factory=list)
    upgrade_applied: bool = False
    upgrade_step_count: int = 0
    artifact_record_id: str | None = None
    artifact_usage: str = "none"
    requested_reference_app_id: str | None = None
    reference_app_usage: str = "none"
    requested_target_app_id: str | None = None
    target_app_usage: str = "create_new_app"
    upgrade_summary: str = ""
    notes: list[str] = field(default_factory=list)
    task_execution_plan: TaskExecutionPlan | None = None
    task_execution_run: TaskExecutionRun | None = None

    def to_mapping(self) -> dict[str, Any]:
        return {
            "execution_mode": self.execution_mode,
            "initial_action": self.initial_action,
            "final_action": self.final_action,
            "initial_blueprint_id": self.initial_blueprint_id,
            "final_blueprint_id": self.final_blueprint_id,
            "blueprint_lineage": self.blueprint_lineage,
            "upgrade_applied": self.upgrade_applied,
            "upgrade_step_count": self.upgrade_step_count,
            "artifact_record_id": self.artifact_record_id,
            "artifact_usage": self.artifact_usage,
            "requested_reference_app_id": self.requested_reference_app_id,
            "reference_app_usage": self.reference_app_usage,
            "requested_target_app_id": self.requested_target_app_id,
            "target_app_usage": self.target_app_usage,
            "upgrade_summary": self.upgrade_summary,
            "notes": self.notes,
            "task_execution_plan": None if self.task_execution_plan is None else self.task_execution_plan.to_mapping(),
            "task_execution_run": None if self.task_execution_run is None else self.task_execution_run.to_mapping(),
        }


@dataclass(slots=True)
class ExpertTaskRequest:
    task: str
    app_name: str
    validation_query: str = ""
    description: str = ""
    sample_path: str | None = None
    dataset_id: str | None = None
    document_text: str | None = None
    runtime_files: list[RuntimeFileReference] = field(default_factory=list)
    workflow_mode: str = "native"
    external_service_url: str = "https://postman-echo.com/get"
    service_url_template: str | None = None
    provider_id: str | None = None
    provider_type: str | None = None
    provider_name: str | None = None
    tool_name: str | None = None
    tool_label: str | None = None
    tool_description: str = ""
    tool_parameters: dict[str, dict[str, Any]] = field(default_factory=dict)
    publish_workflow: bool = True
    prefer_reuse: bool = True
    force_refresh_memory: bool = False
    reference_app_id: str | None = None
    target_app_id: str | None = None
    model_profile: str = MODEL_PROFILE_SMALL_TEXT
    preferred_language: str = "zh-CN"
    response_sections: list[str] = field(default_factory=list)
    quality_prompt_suffix: str = ""
    knowledge_retrieval_model: dict[str, Any] = field(default_factory=dict)
    long_text_execution_mode: str = ""
    knowledge_query_mode: str = ""
    published_certification_required: bool | None = None
    synthesize_http_response: bool = True
    synthesize_tool_response: bool = True
    minimal_system_prompt_override: str | None = None
    minimal_user_prompt_template_override: str | None = None
    quality_threshold: float = 0.72
    max_tuning_rounds: int = 3
    auto_tune: bool = True
    enable_openclaw_evaluation: bool = True
    enable_openclaw_tuning: bool = True
    publish_requires_quality_gate: bool = True

    def has_document_source(self) -> bool:
        return bool((self.document_text or "").strip() or self.runtime_files)

    def runtime_file_kinds(self) -> list[str]:
        return [item.file_kind or "" for item in self.runtime_files if item.file_kind]


@dataclass(slots=True)
class ExpertTaskResult:
    route: TaskRouteDecision
    workflow_result: WorkflowSpecResult | None = None
    exploration_memory: ExplorationMemory | None = None
    reused_artifact: WorkflowArtifactRecord | None = None
    registered_artifact: WorkflowArtifactRecord | None = None
    execution_trace: ExpertExecutionTrace | None = None
    run_status: str | None = None
    run_outputs: dict[str, Any] = field(default_factory=dict)
    run_error: str | None = None
    evaluation: ExpertQualityEvaluation | None = None
    quality_gate_passed: bool = False
    tuning_attempts: list[WorkflowTuningAttempt] = field(default_factory=list)
    feasibility_profile: TaskFeasibilityProfile | None = None
