from __future__ import annotations

from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec, WorkflowSpecResult
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
    build_http_service_workflow_graph,
)
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES


class HttpServiceWorkflowService:
    def __init__(self, dify: DifyClient) -> None:
        self._workflow_spec = WorkflowSpecService(dify)

    def build_and_validate(
        self,
        *,
        app_name: str,
        validation_query: str,
        service_url_template: str,
        description: str = "",
        publish: bool = False,
    ) -> WorkflowSpecResult:
        spec = WorkflowSpec(
            app_name=app_name,
            validation_query=validation_query,
            graph=build_http_service_workflow_graph(
                service_url_template=service_url_template,
            ),
            features=DEFAULT_WORKFLOW_FEATURES,
            description=description,
            publish=publish,
            marked_comment="created by ocde http service workflow service",
        )
        return self._workflow_spec.build_and_validate(spec)
