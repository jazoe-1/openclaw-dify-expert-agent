from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


COMPONENT_GENERATION_MINIMAL = "minimal"
COMPONENT_GENERATION_HTTP_SERVICE = "http-service"
COMPONENT_GENERATION_ADVANCED_WORKFLOW = "advanced-workflow"


@dataclass(slots=True)
class ComponentTemplate:
    component_id: str
    title: str
    summary: str
    category: str
    generation_mode: str
    default_app_name: str
    validation_query: str
    validation_inputs: dict[str, Any] = field(default_factory=dict)
    description: str = ""
    enterprise_objective: str = ""
    llm_problem_focus: str = ""
    supported_scenarios: list[str] = field(default_factory=list)
    non_goals: list[str] = field(default_factory=list)
    input_requirements: list[str] = field(default_factory=list)
    output_requirements: list[str] = field(default_factory=list)
    risk_controls: list[str] = field(default_factory=list)
    preferred_language: str = "zh-CN"
    recommended_model_profile: str = "small_text"
    system_prompt: str = ""
    user_prompt_template: str = "{{#start.query#}}"
    response_sections: list[str] = field(default_factory=list)
    quality_prompt_suffix: str = ""
    service_path: str | None = None
    service_query_param: str = "query"
    example_input: str = ""
    stub_response: dict[str, Any] = field(default_factory=dict)
    runtime_notes: list[str] = field(default_factory=list)
    workflow_builder_id: str = ""

    def build_service_url_template(self, service_base_url: str) -> str:
        if self.generation_mode != COMPONENT_GENERATION_HTTP_SERVICE or not self.service_path:
            raise ValueError(f"Component {self.component_id} is not an HTTP service component.")
        normalized_base = service_base_url.rstrip("/")
        path = self.service_path if self.service_path.startswith("/") else f"/{self.service_path}"
        return f"{normalized_base}{path}?{self.service_query_param}={{{{#start.query#}}}}"

    def to_mapping(self) -> dict[str, Any]:
        payload = {
            "component_id": self.component_id,
            "title": self.title,
            "summary": self.summary,
            "category": self.category,
            "generation_mode": self.generation_mode,
            "default_app_name": self.default_app_name,
            "validation_query": self.validation_query,
            "validation_inputs": self.validation_inputs,
            "description": self.description,
            "enterprise_objective": self.enterprise_objective,
            "llm_problem_focus": self.llm_problem_focus,
            "supported_scenarios": self.supported_scenarios,
            "non_goals": self.non_goals,
            "input_requirements": self.input_requirements,
            "output_requirements": self.output_requirements,
            "risk_controls": self.risk_controls,
            "preferred_language": self.preferred_language,
            "recommended_model_profile": self.recommended_model_profile,
            "system_prompt": self.system_prompt,
            "user_prompt_template": self.user_prompt_template,
            "response_sections": self.response_sections,
            "quality_prompt_suffix": self.quality_prompt_suffix,
            "service_path": self.service_path,
            "service_query_param": self.service_query_param,
            "example_input": self.example_input,
            "stub_response": self.stub_response,
            "runtime_notes": self.runtime_notes,
            "workflow_builder_id": self.workflow_builder_id,
        }
        return payload


@dataclass(slots=True)
class ComponentBuildResult:
    component_id: str
    title: str
    generation_mode: str
    app_name: str
    run_status: str | None
    run_outputs: dict[str, Any] = field(default_factory=dict)
    run_error: str | None = None
    app_id: str | None = None
    workflow_run_id: str | None = None
    task_id: str | None = None
    published: bool = False
    service_url_template: str | None = None

    def to_mapping(self) -> dict[str, Any]:
        return {
            "component_id": self.component_id,
            "title": self.title,
            "generation_mode": self.generation_mode,
            "app_name": self.app_name,
            "run_status": self.run_status,
            "run_outputs": self.run_outputs,
            "run_error": self.run_error,
            "app_id": self.app_id,
            "workflow_run_id": self.workflow_run_id,
            "task_id": self.task_id,
            "published": self.published,
            "service_url_template": self.service_url_template,
        }
