from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


TASK_ROUTE_REUSE_PUBLISHED = "reuse_published_workflow"
TASK_ROUTE_BUILD_BLUEPRINT = "build_from_blueprint"
TASK_ROUTE_MISSING_INPUTS = "missing_inputs"
TASK_ROUTE_NO_MATCH = "no_match"

MODEL_PROFILE_DEFAULT = "default"
MODEL_PROFILE_SMALL_TEXT = "small_text"
MODEL_PROFILE_BALANCED_TEXT = "balanced_text"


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
    created_at: str = ""
    updated_at: str = ""
    last_run_status: str | None = None
    last_run_source: str | None = None
    last_run_outputs_preview: str = ""
    preferred_language: str = "zh-CN"
    recommended_model_profile: str = MODEL_PROFILE_SMALL_TEXT
    reuse_count: int = 0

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
            created_at=str(payload.get("created_at") or "").strip(),
            updated_at=str(payload.get("updated_at") or "").strip(),
            last_run_status=(str(payload["last_run_status"]).strip() if payload.get("last_run_status") else None),
            last_run_source=(str(payload["last_run_source"]).strip() if payload.get("last_run_source") else None),
            last_run_outputs_preview=str(payload.get("last_run_outputs_preview") or "").strip(),
            preferred_language=str(payload.get("preferred_language") or "zh-CN").strip() or "zh-CN",
            recommended_model_profile=(
                str(payload.get("recommended_model_profile") or MODEL_PROFILE_SMALL_TEXT).strip()
                or MODEL_PROFILE_SMALL_TEXT
            ),
            reuse_count=int(payload.get("reuse_count") or 0),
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
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_run_status": self.last_run_status,
            "last_run_source": self.last_run_source,
            "last_run_outputs_preview": self.last_run_outputs_preview,
            "preferred_language": self.preferred_language,
            "recommended_model_profile": self.recommended_model_profile,
            "reuse_count": self.reuse_count,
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


@dataclass(slots=True)
class ExpertTaskRequest:
    task: str
    app_name: str
    validation_query: str = ""
    description: str = ""
    sample_path: str | None = None
    dataset_id: str | None = None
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
    model_profile: str = MODEL_PROFILE_SMALL_TEXT


@dataclass(slots=True)
class ExpertTaskResult:
    route: TaskRouteDecision
    workflow_result: WorkflowSpecResult | None = None
    exploration_memory: ExplorationMemory | None = None
    reused_artifact: WorkflowArtifactRecord | None = None
    registered_artifact: WorkflowArtifactRecord | None = None
    run_status: str | None = None
    run_outputs: dict[str, Any] = field(default_factory=dict)
    run_error: str | None = None
