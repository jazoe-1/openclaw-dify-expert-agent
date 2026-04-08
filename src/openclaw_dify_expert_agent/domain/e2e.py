from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from openclaw_dify_expert_agent.domain.models import ProbeResult


@dataclass(slots=True)
class ExpertE2EScenario:
    scenario_id: str
    title: str
    task: str
    validation_query: str
    description: str = ""
    workflow_mode: str = "native"
    model_profile: str = "small_text"
    preferred_language: str = "zh-CN"
    expected_blueprint_ids: list[str] = field(default_factory=list)
    expected_final_blueprint_ids: list[str] = field(default_factory=list)
    allowed_actions: list[str] = field(default_factory=list)
    expected_execution_modes: list[str] = field(default_factory=list)
    min_tuning_attempt_count: int = 0
    request_overrides: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "task": self.task,
            "validation_query": self.validation_query,
            "description": self.description,
            "workflow_mode": self.workflow_mode,
            "model_profile": self.model_profile,
            "preferred_language": self.preferred_language,
            "expected_blueprint_ids": self.expected_blueprint_ids,
            "expected_final_blueprint_ids": self.expected_final_blueprint_ids,
            "allowed_actions": self.allowed_actions,
            "expected_execution_modes": self.expected_execution_modes,
            "min_tuning_attempt_count": self.min_tuning_attempt_count,
            "request_overrides": self.request_overrides,
            "tags": self.tags,
        }


@dataclass(slots=True)
class ExpertE2EScenarioResult:
    scenario_id: str
    title: str
    app_name: str
    success: bool
    initial_route_action: str | None = None
    route_action: str | None = None
    initial_blueprint_id: str | None = None
    final_blueprint_id: str | None = None
    execution_mode: str | None = None
    upgrade_applied: bool = False
    upgrade_step_count: int = 0
    artifact_usage: str | None = None
    reference_app_usage: str | None = None
    planning_source: str | None = None
    run_status: str | None = None
    quality_gate_passed: bool = False
    evaluation_score: float | None = None
    workflow_app_id: str | None = None
    workflow_run_id: str | None = None
    tuning_attempt_count: int = 0
    run_error: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "app_name": self.app_name,
            "success": self.success,
            "initial_route_action": self.initial_route_action,
            "route_action": self.route_action,
            "initial_blueprint_id": self.initial_blueprint_id,
            "final_blueprint_id": self.final_blueprint_id,
            "execution_mode": self.execution_mode,
            "upgrade_applied": self.upgrade_applied,
            "upgrade_step_count": self.upgrade_step_count,
            "artifact_usage": self.artifact_usage,
            "reference_app_usage": self.reference_app_usage,
            "planning_source": self.planning_source,
            "run_status": self.run_status,
            "quality_gate_passed": self.quality_gate_passed,
            "evaluation_score": self.evaluation_score,
            "workflow_app_id": self.workflow_app_id,
            "workflow_run_id": self.workflow_run_id,
            "tuning_attempt_count": self.tuning_attempt_count,
            "run_error": self.run_error,
            "details": self.details,
        }


@dataclass(slots=True)
class ExpertE2ESuiteReport:
    generated_at: str
    sample_path: str | None = None
    dataset_id: str | None = None
    scenario_ids: list[str] = field(default_factory=list)
    health_probes: list[ProbeResult] = field(default_factory=list)
    results: list[ExpertE2EScenarioResult] = field(default_factory=list)

    @property
    def success(self) -> bool:
        health_ok = all(probe.status.value != "error" for probe in self.health_probes)
        return health_ok and all(item.success for item in self.results)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "sample_path": self.sample_path,
            "dataset_id": self.dataset_id,
            "scenario_ids": self.scenario_ids,
            "success": self.success,
            "health_probes": [
                {
                    "name": probe.name,
                    "status": probe.status.value,
                    "detail": probe.detail,
                    "metadata": probe.metadata,
                }
                for probe in self.health_probes
            ],
            "results": [item.to_mapping() for item in self.results],
        }
