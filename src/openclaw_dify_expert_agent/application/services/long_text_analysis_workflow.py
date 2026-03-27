from __future__ import annotations

from typing import Any

from openclaw_dify_expert_agent.application.services.llm_model_selection import LLMModelSelectionService
from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.expert import MODEL_PROFILE_BALANCED_TEXT
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.workflow_compile import LONG_TEXT_EXECUTION_AUTO
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec, WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
    build_long_text_analysis_workflow_graph,
)
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES


DEFAULT_LONG_TEXT_RESPONSE_SECTIONS = [
    "执行摘要",
    "关键结论",
    "主要风险",
    "后续动作",
    "证据与范围",
]


class LongTextAnalysisWorkflowService:
    def __init__(self, dify: DifyClient) -> None:
        self._workflow_spec = WorkflowSpecService(dify)
        self._model_selection = LLMModelSelectionService(dify)

    def build_and_validate(
        self,
        *,
        app_name: str,
        validation_inputs: dict[str, Any],
        description: str = "",
        publish: bool = False,
        model_profile: str = MODEL_PROFILE_BALANCED_TEXT,
        model_provider: str | None = None,
        model_name: str | None = None,
        preferred_language: str = "zh-CN",
        response_sections: list[str] | None = None,
        task_profile: TaskFeasibilityProfile | None = None,
        execution_mode: str = LONG_TEXT_EXECUTION_AUTO,
        published_certification_required: bool | None = None,
    ) -> WorkflowSpecResult:
        _, model = self._model_selection.select_model(
            profile=model_profile,
            model_provider=model_provider,
            model_name=model_name,
            feasibility_profile=task_profile,
            build_strategy="advanced-suite",
        )
        if model is None:
            raise RuntimeError("No chat-capable model is available for long-text analysis.")

        graph = build_long_text_analysis_workflow_graph(
            model_provider=str(model["provider"]),
            model_name=str(model["model"]),
            preferred_language=preferred_language,
            response_sections=response_sections or DEFAULT_LONG_TEXT_RESPONSE_SECTIONS,
            execution_mode=execution_mode,
        )
        normalized_inputs = {
            str(key): value
            for key, value in validation_inputs.items()
            if str(key).strip()
        }
        validation_query = str(
            normalized_inputs.get("analysis_goal")
            or normalized_inputs.get("query")
            or normalized_inputs.get("document_text")
            or "长文本分析验证"
        ).strip() or "长文本分析验证"
        spec = WorkflowSpec(
            app_name=app_name,
            validation_query=validation_query,
            validation_inputs=normalized_inputs,
            graph=graph,
            features=DEFAULT_WORKFLOW_FEATURES,
            description=description,
            publish=publish,
            marked_comment="created by ocde long text analysis workflow service",
            fallback_to_published_on_failure=publish,
            published_validation_user="ocde-long-text-validator",
            published_certification_required=bool(publish and published_certification_required),
        )
        return self._workflow_spec.build_and_validate(spec)
