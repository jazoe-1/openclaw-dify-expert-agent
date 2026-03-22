from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from openclaw_dify_expert_agent.domain.models import ProbeResult
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


@dataclass(slots=True)
class WorkspaceResourceCatalog:
    probes: list[ProbeResult] = field(default_factory=list)
    tools_by_kind: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    datasource_plugins: list[dict[str, Any]] = field(default_factory=list)
    datasets: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class PreparedSampleDataset:
    dataset_id: str
    dataset_name: str
    document_id: str
    document_name: str
    indexing_status: str
    query: str
    retrieval_model: dict[str, Any] = field(default_factory=dict)
    hit_testing: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class KnowledgeValidationResult:
    dataset_id: str
    dataset_name: str
    document_id: str
    document_name: str
    indexing_status: str
    query: str
    retrieval_model: dict[str, Any] = field(default_factory=dict)
    hit_testing: dict[str, Any] = field(default_factory=dict)
    workflow_result: WorkflowSpecResult | None = None


@dataclass(slots=True)
class ComplexWorkflowValidationResult:
    dataset: PreparedSampleDataset
    external_service_url: str
    time_tool_provider_id: str
    time_tool_name: str
    workflow_result: WorkflowSpecResult


@dataclass(slots=True)
class NamedWorkflowValidationResult:
    scenario: str
    workflow_result: WorkflowSpecResult


@dataclass(slots=True)
class AdvancedNodeValidationSuiteResult:
    iteration_workflow: NamedWorkflowValidationResult
    loop_workflow: NamedWorkflowValidationResult
    native_knowledge_workflow: NamedWorkflowValidationResult
    dataset: PreparedSampleDataset | None = None
