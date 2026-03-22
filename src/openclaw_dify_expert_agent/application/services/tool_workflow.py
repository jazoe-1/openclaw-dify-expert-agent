from __future__ import annotations

from typing import Any

from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec, WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
    build_tool_workflow_graph,
)
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES


class ToolWorkflowService:
    def __init__(self, dify: DifyClient) -> None:
        self._workflow_spec = WorkflowSpecService(dify)

    def build_and_validate(
        self,
        *,
        app_name: str,
        validation_query: str,
        provider_id: str,
        provider_type: str,
        provider_name: str,
        tool_name: str,
        tool_label: str,
        tool_description: str,
        tool_parameters: dict[str, dict[str, Any]],
        description: str = "",
        publish: bool = False,
    ) -> WorkflowSpecResult:
        spec = WorkflowSpec(
            app_name=app_name,
            validation_query=validation_query,
            graph=build_tool_workflow_graph(
                provider_id=provider_id,
                provider_type=provider_type,
                provider_name=provider_name,
                tool_name=tool_name,
                tool_label=tool_label,
                tool_description=tool_description,
                tool_parameters=tool_parameters,
            ),
            features=DEFAULT_WORKFLOW_FEATURES,
            description=description,
            publish=publish,
            marked_comment="created by ocde tool workflow service",
        )
        return self._workflow_spec.build_and_validate(spec)
