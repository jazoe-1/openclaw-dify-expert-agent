from __future__ import annotations

from pathlib import Path

from openclaw_dify_expert_agent.application.services.knowledge_validation import (
    KnowledgeValidationService,
)
from openclaw_dify_expert_agent.application.services.workflow_spec import WorkflowSpecService
from openclaw_dify_expert_agent.domain.advanced_validation import (
    AdvancedNodeValidationSuiteResult,
    NamedWorkflowValidationResult,
)
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpec
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
    build_iteration_validation_workflow_graph,
    build_loop_validation_workflow_graph,
    build_native_knowledge_advanced_workflow_graph,
)
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient
from openclaw_dify_expert_agent.infrastructure.dify.graph_factory import DEFAULT_WORKFLOW_FEATURES


class AdvancedNodeValidationService:
    def __init__(self, dify: DifyClient) -> None:
        self._workflow_spec = WorkflowSpecService(dify)
        self._knowledge_validation = KnowledgeValidationService(dify)

    def validate_suite(
        self,
        *,
        sample_path: Path,
        validation_query: str,
        app_name_prefix: str,
        description: str = "",
        publish_workflow: bool = False,
    ) -> AdvancedNodeValidationSuiteResult:
        iteration_workflow = self._build_named_workflow(
            scenario="iteration",
            app_name=f"{app_name_prefix} 迭代校验",
            validation_query=validation_query,
            graph=build_iteration_validation_workflow_graph(),
            description=description,
            publish_workflow=publish_workflow,
            marked_comment="created by ocde iteration validation service",
        )
        loop_workflow = self._build_named_workflow(
            scenario="loop",
            app_name=f"{app_name_prefix} 循环校验",
            validation_query=validation_query,
            graph=build_loop_validation_workflow_graph(),
            description=description,
            publish_workflow=publish_workflow,
            marked_comment="created by ocde loop validation service",
        )

        prepared = self._knowledge_validation.prepare_sample_dataset(
            sample_path=sample_path,
            validation_query=validation_query,
        )
        native_knowledge_workflow = self._build_named_workflow(
            scenario="native-knowledge-iteration-loop",
            app_name=f"{app_name_prefix} 原生知识高级节点校验",
            validation_query=validation_query,
            graph=build_native_knowledge_advanced_workflow_graph(
                dataset_id=prepared.dataset_id,
            ),
            description=description,
            publish_workflow=publish_workflow,
            marked_comment="created by ocde native knowledge advanced validation service",
            fallback_to_published_on_failure=publish_workflow,
            published_validation_user="ocde-advanced-validator",
        )

        return AdvancedNodeValidationSuiteResult(
            iteration_workflow=iteration_workflow,
            loop_workflow=loop_workflow,
            native_knowledge_workflow=native_knowledge_workflow,
            dataset=prepared,
        )

    def validate_existing_dataset_suite(
        self,
        *,
        dataset_id: str,
        validation_query: str,
        app_name_prefix: str,
        description: str = "",
        publish_workflow: bool = False,
    ) -> AdvancedNodeValidationSuiteResult:
        iteration_workflow = self._build_named_workflow(
            scenario="iteration",
            app_name=f"{app_name_prefix} 迭代校验",
            validation_query=validation_query,
            graph=build_iteration_validation_workflow_graph(),
            description=description,
            publish_workflow=publish_workflow,
            marked_comment="created by ocde iteration validation service",
        )
        loop_workflow = self._build_named_workflow(
            scenario="loop",
            app_name=f"{app_name_prefix} 循环校验",
            validation_query=validation_query,
            graph=build_loop_validation_workflow_graph(),
            description=description,
            publish_workflow=publish_workflow,
            marked_comment="created by ocde loop validation service",
        )
        native_knowledge_workflow = self._build_named_workflow(
            scenario="native-knowledge-iteration-loop",
            app_name=f"{app_name_prefix} 原生知识高级节点校验",
            validation_query=validation_query,
            graph=build_native_knowledge_advanced_workflow_graph(
                dataset_id=dataset_id,
            ),
            description=description,
            publish_workflow=publish_workflow,
            marked_comment="created by ocde native knowledge advanced validation service",
            fallback_to_published_on_failure=publish_workflow,
            published_validation_user="ocde-advanced-validator",
        )
        return AdvancedNodeValidationSuiteResult(
            iteration_workflow=iteration_workflow,
            loop_workflow=loop_workflow,
            native_knowledge_workflow=native_knowledge_workflow,
            dataset=None,
        )

    def _build_named_workflow(
        self,
        *,
        scenario: str,
        app_name: str,
        validation_query: str,
        graph: dict,
        description: str,
        publish_workflow: bool,
        marked_comment: str,
        fallback_to_published_on_failure: bool = False,
        published_validation_user: str = "ocde-validator",
    ) -> NamedWorkflowValidationResult:
        workflow_result = self._workflow_spec.build_and_validate(
            WorkflowSpec(
                app_name=app_name,
                validation_query=validation_query,
                graph=graph,
                features=DEFAULT_WORKFLOW_FEATURES,
                description=description,
                publish=publish_workflow,
                marked_comment=marked_comment,
                fallback_to_published_on_failure=fallback_to_published_on_failure,
                published_validation_user=published_validation_user,
            )
        )
        return NamedWorkflowValidationResult(
            scenario=scenario,
            workflow_result=workflow_result,
        )
