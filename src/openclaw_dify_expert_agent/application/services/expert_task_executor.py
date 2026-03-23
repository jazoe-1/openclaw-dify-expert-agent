from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openclaw_dify_expert_agent.application.services.advanced_node_validation import (
    AdvancedNodeValidationService,
)
from openclaw_dify_expert_agent.application.services.blueprint_registry import (
    BlueprintRegistryService,
)
from openclaw_dify_expert_agent.application.services.complex_capability_workflow import (
    ComplexCapabilityWorkflowService,
)
from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService
from openclaw_dify_expert_agent.application.services.exploration_memory import (
    ExplorationMemoryService,
)
from openclaw_dify_expert_agent.application.services.http_service_workflow import (
    HttpServiceWorkflowService,
)
from openclaw_dify_expert_agent.application.services.knowledge_validation import (
    KnowledgeValidationService,
)
from openclaw_dify_expert_agent.application.services.minimal_workflow import (
    MinimalWorkflowService,
)
from openclaw_dify_expert_agent.application.services.published_workflow import (
    PublishedWorkflowService,
)
from openclaw_dify_expert_agent.application.services.task_router import TaskRouterService
from openclaw_dify_expert_agent.application.services.tool_workflow import ToolWorkflowService
from openclaw_dify_expert_agent.domain.expert import (
    CapabilityBlueprint,
    ExpertTaskRequest,
    ExpertTaskResult,
    TaskRouteDecision,
    WorkflowArtifactRecord,
    TASK_ROUTE_BUILD_BLUEPRINT,
    TASK_ROUTE_MISSING_INPUTS,
    TASK_ROUTE_REUSE_PUBLISHED,
)
from openclaw_dify_expert_agent.domain.workflow import MinimalWorkflowRequest
from openclaw_dify_expert_agent.domain.workflow_spec import WorkflowSpecResult


class ExpertTaskExecutorService:
    def __init__(
        self,
        *,
        state: ExpertStateService,
        memory: ExplorationMemoryService,
        blueprints: BlueprintRegistryService,
        router: TaskRouterService,
        published_workflows: PublishedWorkflowService,
        minimal_workflow: MinimalWorkflowService,
        http_workflow: HttpServiceWorkflowService,
        tool_workflow: ToolWorkflowService,
        knowledge_validation: KnowledgeValidationService,
        complex_workflow: ComplexCapabilityWorkflowService,
        advanced_nodes: AdvancedNodeValidationService,
    ) -> None:
        self._state = state
        self._memory = memory
        self._blueprints = blueprints
        self._router = router
        self._published_workflows = published_workflows
        self._minimal_workflow = minimal_workflow
        self._http_workflow = http_workflow
        self._tool_workflow = tool_workflow
        self._knowledge_validation = knowledge_validation
        self._complex_workflow = complex_workflow
        self._advanced_nodes = advanced_nodes

    def execute(self, request: ExpertTaskRequest) -> ExpertTaskResult:
        memory = self._memory.load()
        if request.force_refresh_memory or memory is None:
            memory, _ = self._memory.refresh(
                reference_app_id=request.reference_app_id,
                snapshot_blocks=bool(request.reference_app_id),
            )

        artifacts = self._state.list_workflow_artifacts()
        blueprints = self._blueprints.list_blueprints()
        route = self._router.route(
            request=request,
            blueprints=blueprints,
            workflow_artifacts=artifacts,
            exploration_memory=memory,
        )

        if route.action == TASK_ROUTE_REUSE_PUBLISHED:
            artifact = next((item for item in artifacts if item.record_id == route.artifact_record_id), None)
            if artifact is None:
                return ExpertTaskResult(
                    route=route,
                    exploration_memory=memory,
                    run_status="failed",
                    run_error="Route selected a reusable workflow record that no longer exists.",
                )
            validation_query = request.validation_query.strip() or request.task.strip()
            result = self._published_workflows.run(
                app_id=artifact.app_id,
                app_name=artifact.app_name,
                mode=artifact.mode,
                inputs={"query": validation_query},
            )
            updated_artifact = self._state.increment_reuse(artifact.record_id) or artifact
            return ExpertTaskResult(
                route=route,
                workflow_result=result,
                exploration_memory=memory,
                reused_artifact=updated_artifact,
                run_status=result.run_status,
                run_outputs=result.run_outputs,
                run_error=result.run_error,
            )

        if route.action == TASK_ROUTE_MISSING_INPUTS:
            return ExpertTaskResult(
                route=route,
                exploration_memory=memory,
                run_status="blocked",
                run_error=f"Missing required inputs: {', '.join(route.missing_inputs)}",
            )

        if route.action != TASK_ROUTE_BUILD_BLUEPRINT or route.blueprint_id is None:
            return ExpertTaskResult(
                route=route,
                exploration_memory=memory,
                run_status="failed",
                run_error=route.reason,
            )

        blueprint = next((item for item in blueprints if item.blueprint_id == route.blueprint_id), None)
        if blueprint is None:
            return ExpertTaskResult(
                route=route,
                exploration_memory=memory,
                run_status="failed",
                run_error=f"Blueprint {route.blueprint_id} not found.",
            )

        build = self._build_from_blueprint(request=request, blueprint=blueprint, route=route)
        result = build["result"]
        registered = None
        if result.run_status == "succeeded":
            registered = self._register_artifacts(
                request=request,
                blueprint=blueprint,
                primary_result=result,
                extra_results=build.get("extra_results") or [],
                bound_dataset_ids=build.get("bound_dataset_ids") or [],
                bound_tool_ids=build.get("bound_tool_ids") or [],
                external_service_urls=build.get("external_service_urls") or [],
                recommended_model_profile=route.recommended_model_profile,
            )

        return ExpertTaskResult(
            route=route,
            workflow_result=result,
            exploration_memory=memory,
            registered_artifact=registered,
            run_status=result.run_status,
            run_outputs=result.run_outputs,
            run_error=result.run_error,
        )

    def _build_from_blueprint(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        route: TaskRouteDecision,
    ) -> dict[str, Any]:
        validation_query = request.validation_query.strip() or blueprint.default_validation_query or request.task.strip()

        if blueprint.build_strategy == "minimal":
            result = self._minimal_workflow.build_and_validate(
                MinimalWorkflowRequest(
                    app_name=request.app_name,
                    validation_query=validation_query,
                    description=request.description,
                    model_profile=route.recommended_model_profile,
                    publish=request.publish_workflow,
                )
            )
            return {"result": self._to_spec_result(result)}

        if blueprint.build_strategy == "http-service":
            result = self._http_workflow.build_and_validate(
                app_name=request.app_name,
                validation_query=validation_query,
                service_url_template=request.service_url_template or "",
                description=request.description,
                publish=request.publish_workflow,
            )
            return {
                "result": result,
                "external_service_urls": [request.service_url_template] if request.service_url_template else [],
            }

        if blueprint.build_strategy == "tool":
            result = self._tool_workflow.build_and_validate(
                app_name=request.app_name,
                validation_query=validation_query,
                provider_id=request.provider_id or "",
                provider_type=request.provider_type or "",
                provider_name=request.provider_name or "",
                tool_name=request.tool_name or "",
                tool_label=request.tool_label or request.tool_name or "tool",
                tool_description=request.tool_description,
                tool_parameters=request.tool_parameters,
                description=request.description,
                publish=request.publish_workflow,
            )
            bound_tool = []
            if request.provider_id and request.tool_name:
                bound_tool.append(f"{request.provider_id}::{request.tool_name}")
            return {"result": result, "bound_tool_ids": bound_tool}

        if blueprint.build_strategy in {"knowledge-native", "knowledge-api"}:
            workflow_mode = "native" if blueprint.build_strategy == "knowledge-native" else "api-retrieval"
            if request.dataset_id:
                result = self._knowledge_validation.build_existing_dataset_workflow(
                    app_name=request.app_name,
                    validation_query=validation_query,
                    dataset_id=request.dataset_id,
                    description=request.description,
                    publish_workflow=request.publish_workflow,
                    workflow_mode=workflow_mode,
                    model_profile=route.recommended_model_profile,
                )
                return {"result": result, "bound_dataset_ids": [request.dataset_id]}

            sample_result = self._knowledge_validation.create_sample_dataset_and_validate(
                sample_path=Path(request.sample_path or ""),
                validation_query=validation_query,
                app_name=request.app_name,
                description=request.description,
                publish_workflow=request.publish_workflow,
                workflow_mode=workflow_mode,
                model_profile=route.recommended_model_profile,
            )
            if sample_result.workflow_result is None:
                raise RuntimeError("Knowledge workflow creation did not return a workflow result.")
            return {"result": sample_result.workflow_result, "bound_dataset_ids": [sample_result.dataset_id]}

        if blueprint.build_strategy == "complex":
            if request.dataset_id:
                result = self._complex_workflow.build_existing_dataset_workflow(
                    app_name=request.app_name,
                    validation_query=validation_query,
                    dataset_id=request.dataset_id,
                    description=request.description,
                    publish_workflow=request.publish_workflow,
                    external_service_url=request.external_service_url,
                    model_profile=route.recommended_model_profile,
                )
                return {
                    "result": result,
                    "bound_dataset_ids": [request.dataset_id],
                    "bound_tool_ids": ["time::current_time"],
                    "external_service_urls": [request.external_service_url],
                }

            sample_result = self._complex_workflow.create_sample_dataset_and_validate(
                sample_path=Path(request.sample_path or ""),
                validation_query=validation_query,
                app_name=request.app_name,
                description=request.description,
                publish_workflow=request.publish_workflow,
                external_service_url=request.external_service_url,
                model_profile=route.recommended_model_profile,
            )
            return {
                "result": sample_result.workflow_result,
                "bound_dataset_ids": [sample_result.dataset.dataset_id],
                "bound_tool_ids": [f"{sample_result.time_tool_provider_id}::{sample_result.time_tool_name}"],
                "external_service_urls": [sample_result.external_service_url],
            }

        if blueprint.build_strategy == "advanced-suite":
            if request.dataset_id:
                suite = self._advanced_nodes.validate_existing_dataset_suite(
                    dataset_id=request.dataset_id,
                    validation_query=validation_query,
                    app_name_prefix=request.app_name,
                    description=request.description,
                    publish_workflow=request.publish_workflow,
                )
                combined = self._combine_suite_result(suite)
                return {
                    "result": combined,
                    "extra_results": [
                        suite.iteration_workflow.workflow_result,
                        suite.loop_workflow.workflow_result,
                        suite.native_knowledge_workflow.workflow_result,
                    ],
                    "bound_dataset_ids": [request.dataset_id],
                }

            suite = self._advanced_nodes.validate_suite(
                sample_path=Path(request.sample_path or ""),
                validation_query=validation_query,
                app_name_prefix=request.app_name,
                description=request.description,
                publish_workflow=request.publish_workflow,
            )
            combined = self._combine_suite_result(suite)
            return {
                "result": combined,
                "extra_results": [
                    suite.iteration_workflow.workflow_result,
                    suite.loop_workflow.workflow_result,
                    suite.native_knowledge_workflow.workflow_result,
                ],
                "bound_dataset_ids": [] if suite.dataset is None else [suite.dataset.dataset_id],
            }

        raise RuntimeError(f"Unsupported blueprint strategy: {blueprint.build_strategy}")

    def _register_artifacts(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        primary_result: WorkflowSpecResult,
        extra_results: list[WorkflowSpecResult],
        bound_dataset_ids: list[str],
        bound_tool_ids: list[str],
        external_service_urls: list[str],
        recommended_model_profile: str,
    ) -> WorkflowArtifactRecord | None:
        results = [primary_result, *extra_results]
        registered: WorkflowArtifactRecord | None = None
        now = datetime.now(UTC).isoformat()
        for result in results:
            if not result.app_id:
                continue
            record = WorkflowArtifactRecord(
                record_id=f"{blueprint.blueprint_id}-{result.app_id}",
                blueprint_id=blueprint.blueprint_id,
                scenario=blueprint.scenario,
                app_id=result.app_id,
                app_name=result.app_name,
                mode=result.mode,
                validation_query=request.validation_query.strip() or request.task.strip(),
                description=request.description,
                capabilities=blueprint.required_capabilities,
                route_keywords=blueprint.route_keywords,
                node_types=blueprint.node_types,
                bound_dataset_ids=bound_dataset_ids,
                bound_tool_ids=bound_tool_ids,
                external_service_urls=external_service_urls,
                published=result.published,
                published_at=result.published_at,
                created_at=now,
                updated_at=now,
                last_run_status=result.run_status,
                last_run_source=result.run_source,
                last_run_outputs_preview=self._preview_outputs(result.run_outputs),
                recommended_model_profile=recommended_model_profile,
            )
            self._state.upsert_workflow_artifact(record)
            if registered is None:
                registered = record
        return registered

    @staticmethod
    def _combine_suite_result(suite) -> WorkflowSpecResult:
        outputs = {
            "iteration": suite.iteration_workflow.workflow_result.run_outputs,
            "loop": suite.loop_workflow.workflow_result.run_outputs,
            "native_knowledge": suite.native_knowledge_workflow.workflow_result.run_outputs,
        }
        statuses = [
            suite.iteration_workflow.workflow_result.run_status,
            suite.loop_workflow.workflow_result.run_status,
            suite.native_knowledge_workflow.workflow_result.run_status,
        ]
        errors = [
            item
            for item in (
                suite.iteration_workflow.workflow_result.run_error,
                suite.loop_workflow.workflow_result.run_error,
                suite.native_knowledge_workflow.workflow_result.run_error,
            )
            if item
        ]
        return WorkflowSpecResult(
            app_id=suite.native_knowledge_workflow.workflow_result.app_id,
            app_name=suite.native_knowledge_workflow.workflow_result.app_name,
            mode=suite.native_knowledge_workflow.workflow_result.mode,
            draft_hash=suite.native_knowledge_workflow.workflow_result.draft_hash,
            workflow_run_id=suite.native_knowledge_workflow.workflow_result.workflow_run_id,
            task_id=suite.native_knowledge_workflow.workflow_result.task_id,
            run_source=suite.native_knowledge_workflow.workflow_result.run_source,
            run_status="succeeded" if all(status == "succeeded" for status in statuses) else "failed",
            run_outputs=outputs,
            run_error=" | ".join(errors) if errors else None,
            published=suite.native_knowledge_workflow.workflow_result.published,
            published_at=suite.native_knowledge_workflow.workflow_result.published_at,
        )

    @staticmethod
    def _preview_outputs(outputs: dict[str, object]) -> str:
        if not outputs:
            return ""
        if "text" in outputs and isinstance(outputs["text"], str):
            return outputs["text"][:400]
        return str(outputs)[:400]

    @staticmethod
    def _to_spec_result(result) -> WorkflowSpecResult:
        return WorkflowSpecResult(
            app_id=result.app_id,
            app_name=result.app_name,
            mode=result.mode,
            draft_hash=result.draft_hash,
            workflow_run_id=result.workflow_run_id,
            task_id=result.task_id,
            run_status=result.run_status,
            run_outputs=result.run_outputs,
            run_error=result.run_error,
            published=result.published,
            published_at=result.published_at,
        )
