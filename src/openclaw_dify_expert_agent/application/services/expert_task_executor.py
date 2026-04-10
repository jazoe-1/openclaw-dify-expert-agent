from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
import re
from typing import Any

from openclaw_dify_expert_agent.application.services.advanced_node_validation import (
    AdvancedNodeValidationService,
)
from openclaw_dify_expert_agent.application.services.artifact_lifecycle_governor import (
    ArtifactLifecycleGovernorService,
)
from openclaw_dify_expert_agent.application.services.execution_observability import (
    ExecutionObservabilityService,
)
from openclaw_dify_expert_agent.application.services.blueprint_registry import BlueprintRegistryService
from openclaw_dify_expert_agent.application.services.complex_capability_workflow import (
    ComplexCapabilityWorkflowService,
)
from openclaw_dify_expert_agent.application.services.expert_quality_evaluator import (
    ExpertQualityEvaluatorService,
)
from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService
from openclaw_dify_expert_agent.application.services.expert_workflow_tuner import (
    ExpertWorkflowTunerService,
)
from openclaw_dify_expert_agent.application.services.exploration_memory import (
    ExplorationMemoryService,
)
from openclaw_dify_expert_agent.application.services.http_service_workflow import (
    HttpServiceWorkflowService,
)
from openclaw_dify_expert_agent.application.services.knowledge_validation import (
    KnowledgeValidationService,
)
from openclaw_dify_expert_agent.application.services.long_text_analysis_workflow import (
    LongTextAnalysisWorkflowService,
)
from openclaw_dify_expert_agent.application.services.minimal_workflow import (
    MinimalWorkflowService,
)
from openclaw_dify_expert_agent.application.services.published_workflow import (
    PublishedWorkflowService,
)
from openclaw_dify_expert_agent.application.services.runtime_file_ingestion import (
    RuntimeFileIngestionService,
)
from openclaw_dify_expert_agent.application.services.strategy_guard import StrategyGuardService
from openclaw_dify_expert_agent.application.services.task_router import TaskRouterService
from openclaw_dify_expert_agent.application.services.task_feasibility_profiler import (
    TaskFeasibilityProfilerService,
)
from openclaw_dify_expert_agent.application.services.task_stage_orchestrator import (
    TaskStageOrchestratorService,
)
from openclaw_dify_expert_agent.application.services.tool_definition_resolver import (
    ToolDefinitionResolverService,
)
from openclaw_dify_expert_agent.application.services.tool_workflow import ToolWorkflowService
from openclaw_dify_expert_agent.application.services.workflow_publication import (
    WorkflowPublicationService,
)
from openclaw_dify_expert_agent.application.services.workflow_graph_compiler import (
    WorkflowGraphCompilerService,
)
from openclaw_dify_expert_agent.domain.expert import (
    TASK_ROUTE_BUILD_BLUEPRINT,
    TASK_ROUTE_MISSING_INPUTS,
    TASK_ROUTE_NO_MATCH,
    TASK_ROUTE_REUSE_PUBLISHED,
    CapabilityBlueprint,
    ExpertExecutionTrace,
    ExpertTaskRequest,
    ExpertTaskResult,
    TaskRouteDecision,
    WorkflowArtifactRecord,
)
from openclaw_dify_expert_agent.domain.quality import ExpertQualityEvaluation, WorkflowTuningAttempt
from openclaw_dify_expert_agent.domain.runtime_inputs import (
    FILE_KIND_CODE,
    FILE_KIND_DOCUMENT,
    FILE_KIND_SPREADSHEET,
    FILE_KIND_TEXT,
    RUNTIME_FILE_MODE_DATASET_BOUND,
    RUNTIME_FILE_MODE_NONE,
    RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT,
    WorkflowInputContract,
)
from openclaw_dify_expert_agent.domain.task_execution import TaskExecutionRun
from openclaw_dify_expert_agent.domain.workflow import (
    DEFAULT_MINIMAL_SYSTEM_PROMPT,
    MinimalWorkflowRequest,
)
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
        publisher: WorkflowPublicationService,
        evaluator: ExpertQualityEvaluatorService,
        tuner: ExpertWorkflowTunerService,
        minimal_workflow: MinimalWorkflowService,
        http_workflow: HttpServiceWorkflowService,
        tool_workflow: ToolWorkflowService,
        knowledge_validation: KnowledgeValidationService,
        complex_workflow: ComplexCapabilityWorkflowService,
        advanced_nodes: AdvancedNodeValidationService,
        long_text_workflow: LongTextAnalysisWorkflowService | None = None,
        runtime_file_ingestion: RuntimeFileIngestionService | None = None,
        feasibility_profiler: TaskFeasibilityProfilerService | None = None,
        strategy_guard: StrategyGuardService | None = None,
        tool_resolver: ToolDefinitionResolverService | None = None,
        artifact_governor: ArtifactLifecycleGovernorService | None = None,
        observability: ExecutionObservabilityService | None = None,
        compiler: WorkflowGraphCompilerService | None = None,
        stage_orchestrator: TaskStageOrchestratorService | None = None,
    ) -> None:
        self._state = state
        self._memory = memory
        self._blueprints = blueprints
        self._router = router
        self._published_workflows = published_workflows
        self._publisher = publisher
        self._evaluator = evaluator
        self._tuner = tuner
        self._minimal_workflow = minimal_workflow
        self._http_workflow = http_workflow
        self._tool_workflow = tool_workflow
        self._knowledge_validation = knowledge_validation
        self._complex_workflow = complex_workflow
        self._advanced_nodes = advanced_nodes
        self._long_text_workflow = long_text_workflow
        self._runtime_file_ingestion = runtime_file_ingestion or RuntimeFileIngestionService()
        self._feasibility_profiler = feasibility_profiler or TaskFeasibilityProfilerService()
        self._strategy_guard = strategy_guard or StrategyGuardService()
        self._tool_resolver = tool_resolver or ToolDefinitionResolverService()
        self._artifact_governor = artifact_governor or ArtifactLifecycleGovernorService()
        self._observability = observability
        self._compiler = compiler or WorkflowGraphCompilerService()
        self._stage_orchestrator = stage_orchestrator or TaskStageOrchestratorService()

    def execute(self, request: ExpertTaskRequest) -> ExpertTaskResult:
        memory = self._memory.load()
        if request.force_refresh_memory or memory is None:
            memory, _ = self._memory.refresh(
                reference_app_id=request.reference_app_id,
                snapshot_blocks=bool(request.reference_app_id),
            )

        prepared = self._runtime_file_ingestion.normalize_request(request)
        request = prepared.request
        request = self._tool_resolver.resolve_request(
            request=request,
            exploration_memory=memory,
        )
        if request.target_app_id:
            request = replace(request, prefer_reuse=False)

        artifacts = self._state.list_workflow_artifacts()
        blueprints = self._blueprints.list_blueprints()
        route = self._router.route(
            request=request,
            blueprints=blueprints,
            workflow_artifacts=artifacts,
            exploration_memory=memory,
        )
        self._record_event(
            event_type="expert.route.selected",
            payload={
                "task": request.task,
                "app_name": request.app_name,
                "route_action": route.action,
                "blueprint_id": route.blueprint_id,
                "artifact_record_id": route.artifact_record_id,
                "planning_source": route.planning_source,
                "execution_contract_summary": route.execution_contract_summary,
                "feasibility_summary": route.feasibility_summary,
                "task_execution_plan": (
                    None if route.task_execution_plan is None else route.task_execution_plan.to_mapping()
                ),
            },
        )

        if route.action == TASK_ROUTE_REUSE_PUBLISHED:
            artifact = next((item for item in artifacts if item.record_id == route.artifact_record_id), None)
            if artifact is None:
                return self._with_execution_trace(
                    result=ExpertTaskResult(
                        route=route,
                        exploration_memory=memory,
                        run_status="failed",
                        run_error="Route selected a reusable workflow record that no longer exists.",
                    ),
                    request=request,
                    initial_route=route,
                )

            blueprint = self._find_blueprint(artifact.blueprint_id, blueprints)
            if self._should_rebind_dataset_for_uploaded_sample(
                request=request,
                artifact=artifact,
                blueprint=blueprint,
            ):
                if blueprint is None:
                    return self._with_execution_trace(
                        result=ExpertTaskResult(
                            route=route,
                            exploration_memory=memory,
                            reused_artifact=artifact,
                            run_status="failed",
                            run_error=(
                                "Reusable workflow selected for uploaded knowledge rebinding, "
                                f"but blueprint {artifact.blueprint_id} is no longer registered."
                            ),
                        ),
                        request=request,
                        initial_route=route,
                    )

                rebuild_request = self._hydrate_rebuild_request(
                    request=request,
                    artifact=artifact,
                )
                missing_inputs = self._missing_blueprint_inputs(
                    blueprint=blueprint,
                    request=rebuild_request,
                )
                if missing_inputs:
                    return self._with_execution_trace(
                        result=ExpertTaskResult(
                            route=route,
                            exploration_memory=memory,
                            reused_artifact=artifact,
                            run_status="failed",
                            run_error=(
                                "Reusable workflow template matched the uploaded knowledge task, "
                                f"but rebuilding still needs inputs: {', '.join(missing_inputs)}"
                            ),
                        ),
                        request=request,
                        initial_route=route,
                    )

                self._record_event(
                    event_type="expert.reuse.rebind_requested",
                    payload={
                        "artifact_record_id": artifact.record_id,
                        "blueprint_id": blueprint.blueprint_id,
                        "app_id": artifact.app_id,
                    },
                )
                rebuild_route = TaskRouteDecision(
                    action=TASK_ROUTE_BUILD_BLUEPRINT,
                    reason=(
                        f"Reusable workflow {artifact.app_name} matched the task, "
                        "but the uploaded knowledge source requires dataset rebinding before execution."
                    ),
                    blueprint_id=blueprint.blueprint_id,
                    artifact_record_id=artifact.record_id,
                    required_capabilities=route.required_capabilities or blueprint.required_capabilities,
                    recommended_model_profile=request.model_profile.strip() or route.recommended_model_profile,
                    confidence=route.confidence,
                    planning_source=route.planning_source,
                    planning_summary=route.planning_summary,
                    intent_tags=route.intent_tags,
                    strategy_hints=route.strategy_hints,
                    feasibility_profile=route.feasibility_profile,
                    feasibility_summary=route.feasibility_summary,
                    feasibility_warnings=route.feasibility_warnings,
                    execution_contract_summary=route.execution_contract_summary,
                )
                rebuilt = self._run_quality_gated_build(
                    request=rebuild_request,
                    blueprint=blueprint,
                    route=rebuild_route,
                    exploration_memory=memory,
                    available_blueprints=blueprints,
                    initial_route=route,
                    template_artifact_record_id=artifact.record_id,
                )
                rebuilt.reused_artifact = (
                    self._state.increment_reuse(artifact.record_id) or artifact
                    if rebuilt.quality_gate_passed
                    else artifact
                )
                return rebuilt

            validation_query = request.validation_query.strip() or request.task.strip()
            workflow_result = self._published_workflows.run(
                app_id=artifact.app_id,
                app_name=artifact.app_name,
                mode=artifact.mode,
                inputs=self._reuse_inputs(request=request, artifact=artifact, validation_query=validation_query),
                runtime_files=request.runtime_files if artifact.input_contract.accepts_runtime_files else None,
            )
            evaluation = self._evaluator.evaluate(
                request=request,
                route=route,
                blueprint=blueprint,
                workflow_result=workflow_result,
                evaluation_mode="reuse",
            )
            updated_artifact = self._update_artifact_outcome(
                artifact=artifact,
                workflow_result=workflow_result,
                evaluation=evaluation,
                increment_reuse=evaluation.passed,
            )
            self._record_event(
                event_type="expert.reuse.completed",
                payload={
                    "artifact_record_id": updated_artifact.record_id,
                    "app_id": updated_artifact.app_id,
                    "run_status": workflow_result.run_status,
                    "quality_score": evaluation.score,
                    "quality_passed": evaluation.passed,
                    "lifecycle_status": updated_artifact.lifecycle_status,
                },
            )
            if evaluation.passed:
                return self._with_execution_trace(
                    result=ExpertTaskResult(
                        route=route,
                        workflow_result=workflow_result,
                        exploration_memory=memory,
                        reused_artifact=updated_artifact,
                        run_status=workflow_result.run_status,
                        run_outputs=workflow_result.run_outputs,
                        run_error=workflow_result.run_error,
                        evaluation=evaluation,
                        quality_gate_passed=True,
                    ),
                    request=request,
                    initial_route=route,
                )

            if not request.auto_tune or blueprint is None:
                return self._with_execution_trace(
                    result=ExpertTaskResult(
                        route=route,
                        workflow_result=workflow_result,
                        exploration_memory=memory,
                        reused_artifact=updated_artifact,
                        run_status="failed",
                        run_outputs=workflow_result.run_outputs,
                        run_error=self._quality_gate_error(evaluation, workflow_result.run_error),
                        evaluation=evaluation,
                        quality_gate_passed=False,
                    ),
                    request=request,
                    initial_route=route,
                )

            rebuild_request = self._hydrate_rebuild_request(
                request=request,
                artifact=updated_artifact,
            )
            missing_inputs = self._missing_blueprint_inputs(
                blueprint=blueprint,
                request=rebuild_request,
            )
            if missing_inputs:
                return self._with_execution_trace(
                    result=ExpertTaskResult(
                        route=route,
                        workflow_result=workflow_result,
                        exploration_memory=memory,
                        reused_artifact=updated_artifact,
                        run_status="failed",
                        run_outputs=workflow_result.run_outputs,
                        run_error=(
                            f"{self._quality_gate_error(evaluation, workflow_result.run_error)} | "
                            f"Rebuild skipped due to missing inputs: {', '.join(missing_inputs)}"
                        ),
                        evaluation=evaluation,
                        quality_gate_passed=False,
                    ),
                    request=request,
                    initial_route=route,
                )

            rebuild_route = TaskRouteDecision(
                action=TASK_ROUTE_BUILD_BLUEPRINT,
                reason=f"Reusable workflow {artifact.app_name} did not pass the quality gate; rebuilding from blueprint.",
                blueprint_id=blueprint.blueprint_id,
                artifact_record_id=artifact.record_id,
                required_capabilities=blueprint.required_capabilities,
                recommended_model_profile=request.model_profile.strip() or route.recommended_model_profile,
                confidence=route.confidence,
                planning_source=route.planning_source,
                planning_summary=route.planning_summary,
                intent_tags=route.intent_tags,
                strategy_hints=route.strategy_hints,
                feasibility_profile=route.feasibility_profile,
                feasibility_summary=route.feasibility_summary,
                feasibility_warnings=route.feasibility_warnings,
                execution_contract_summary=route.execution_contract_summary,
            )
            rebuilt = self._run_quality_gated_build(
                request=rebuild_request,
                blueprint=blueprint,
                route=rebuild_route,
                exploration_memory=memory,
                available_blueprints=blueprints,
                initial_route=route,
                template_artifact_record_id=artifact.record_id,
            )
            rebuilt.reused_artifact = updated_artifact
            return rebuilt

        if route.action == TASK_ROUTE_MISSING_INPUTS:
            return self._with_execution_trace(
                result=ExpertTaskResult(
                    route=route,
                    exploration_memory=memory,
                    run_status="blocked",
                    run_error=f"Missing required inputs: {', '.join(route.missing_inputs)}",
                ),
                request=request,
                initial_route=route,
            )

        if route.action != TASK_ROUTE_BUILD_BLUEPRINT or route.blueprint_id is None:
            return self._with_execution_trace(
                result=ExpertTaskResult(
                    route=route,
                    exploration_memory=memory,
                    run_status="failed",
                    run_error=route.reason,
                ),
                request=request,
                initial_route=route,
            )

        blueprint = self._find_blueprint(route.blueprint_id, blueprints)
        if blueprint is None:
            return self._with_execution_trace(
                result=ExpertTaskResult(
                    route=route,
                    exploration_memory=memory,
                    run_status="failed",
                    run_error=f"Blueprint {route.blueprint_id} not found.",
                ),
                request=request,
                initial_route=route,
            )

        return self._run_quality_gated_build(
            request=request,
            blueprint=blueprint,
            route=route,
            exploration_memory=memory,
            available_blueprints=blueprints,
        )

    def _run_quality_gated_build(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        route: TaskRouteDecision,
        exploration_memory,
        available_blueprints: list[CapabilityBlueprint],
        initial_route: TaskRouteDecision | None = None,
        template_artifact_record_id: str | None = None,
    ) -> ExpertTaskResult:
        trace_initial_route = initial_route or route
        current_request = replace(request, publish_workflow=False)
        current_blueprint = blueprint
        current_route = route
        execution_run = self._stage_orchestrator.prepare(
            request=current_request,
            route=current_route,
            exploration_memory=exploration_memory,
            available_blueprints=available_blueprints,
        )
        if execution_run is not None:
            self._record_event(
                event_type="expert.task_execution.prepared",
                payload={
                    "app_name": current_request.app_name,
                    "blueprint_id": current_blueprint.blueprint_id,
                    "task_execution_run": execution_run.to_mapping(),
                },
            )
        build = self._build_from_blueprint(
            request=current_request,
            blueprint=current_blueprint,
            route=current_route,
        )
        guard_error = build.get("guard_error")
        if guard_error:
            execution_run = self._stage_orchestrator.mark_build_failed(
                execution_run=execution_run,
                error=guard_error,
            )
            return self._with_execution_trace(
                result=ExpertTaskResult(
                    route=current_route,
                    workflow_result=build["result"],
                    exploration_memory=exploration_memory,
                    run_status="failed",
                    run_outputs=build["result"].run_outputs,
                    run_error=guard_error,
                    quality_gate_passed=False,
                    feasibility_profile=current_route.feasibility_profile,
                ),
                request=request,
                initial_route=trace_initial_route,
                final_route=current_route,
                template_artifact_record_id=template_artifact_record_id,
                task_execution_run=execution_run,
            )
        execution_run = self._stage_orchestrator.enrich_workflow_result(
            execution_run=execution_run,
            request=current_request,
            route=current_route,
            workflow_result=build["result"],
        )
        evaluation = self._evaluator.evaluate(
            request=current_request,
            route=current_route,
            blueprint=current_blueprint,
            workflow_result=build["result"],
            evaluation_mode="build",
        )
        execution_run = self._stage_orchestrator.apply_quality_evaluation(
            execution_run=execution_run,
            workflow_result=build["result"],
            evaluation=evaluation,
        )
        tuning_attempts: list[WorkflowTuningAttempt] = []

        while (
            request.auto_tune
            and not evaluation.passed
            and len(tuning_attempts) < max(0, request.max_tuning_rounds)
            and self._should_continue_tuning(request=current_request, evaluation=evaluation)
        ):
            plan = self._tuner.plan_next_attempt(
                request=current_request,
                blueprint=current_blueprint,
                evaluation=evaluation,
                prior_attempts=tuning_attempts,
                route=current_route,
                workflow_result=build["result"],
                available_blueprints=available_blueprints,
            )
            if plan is None:
                break
            self._record_event(
                event_type="expert.tuning.planned",
                payload={
                    "app_name": current_request.app_name,
                    "current_blueprint_id": current_blueprint.blueprint_id,
                    "strategy": plan.strategy,
                    "target_blueprint_id": plan.target_blueprint_id,
                    "planner_source": plan.planner_source,
                    "confidence": plan.confidence,
                },
            )
            next_blueprint = current_blueprint
            next_route = current_route
            next_request = replace(current_request, **plan.request_overrides)
            if plan.target_blueprint_id and plan.target_blueprint_id != current_blueprint.blueprint_id:
                candidate = self._find_blueprint(plan.target_blueprint_id, available_blueprints)
                if candidate is None:
                    tuning_attempts.append(
                        WorkflowTuningAttempt(
                            round_index=len(tuning_attempts) + 1,
                            strategy=plan.strategy,
                            reason=plan.reason,
                            request_overrides=plan.request_overrides,
                            target_blueprint_id=plan.target_blueprint_id,
                            planner_source=plan.planner_source,
                            run_status="failed",
                            run_error=f"Requested tuning blueprint {plan.target_blueprint_id} was not found.",
                            evaluation=evaluation,
                        )
                    )
                    return self._with_execution_trace(
                        result=ExpertTaskResult(
                            route=current_route,
                            workflow_result=build["result"],
                            exploration_memory=exploration_memory,
                            run_status="failed",
                            run_outputs=build["result"].run_outputs,
                            run_error=f"Requested tuning blueprint {plan.target_blueprint_id} was not found.",
                            evaluation=evaluation,
                            quality_gate_passed=False,
                            tuning_attempts=tuning_attempts,
                            feasibility_profile=current_route.feasibility_profile,
                        ),
                        request=request,
                        initial_route=trace_initial_route,
                        final_route=current_route,
                        template_artifact_record_id=template_artifact_record_id,
                        task_execution_run=execution_run,
                    )
                missing_inputs = self._missing_blueprint_inputs(
                    blueprint=candidate,
                    request=next_request,
                )
                if missing_inputs:
                    tuning_attempts.append(
                        WorkflowTuningAttempt(
                            round_index=len(tuning_attempts) + 1,
                            strategy=plan.strategy,
                            reason=plan.reason,
                            request_overrides=plan.request_overrides,
                            target_blueprint_id=plan.target_blueprint_id,
                            planner_source=plan.planner_source,
                            run_status="skipped",
                            run_error=(
                                f"Requested tuning blueprint {plan.target_blueprint_id} introduces missing inputs: "
                                f"{', '.join(missing_inputs)}"
                            ),
                            evaluation=evaluation,
                        )
                    )
                    break
                next_blueprint = candidate
                next_route = replace(
                    current_route,
                    blueprint_id=candidate.blueprint_id,
                    required_capabilities=candidate.required_capabilities,
                    recommended_model_profile=current_request.model_profile.strip()
                    or current_route.recommended_model_profile,
                )
            current_request = next_request
            current_blueprint = next_blueprint
            current_route = next_route
            execution_run = self._stage_orchestrator.prepare(
                request=current_request,
                route=current_route,
                exploration_memory=exploration_memory,
                available_blueprints=available_blueprints,
            )
            build = self._build_from_blueprint(
                request=current_request,
                blueprint=current_blueprint,
                route=current_route,
            )
            guard_error = build.get("guard_error")
            if guard_error:
                execution_run = self._stage_orchestrator.mark_build_failed(
                    execution_run=execution_run,
                    error=guard_error,
                )
                tuning_attempts.append(
                    WorkflowTuningAttempt(
                        round_index=len(tuning_attempts) + 1,
                        strategy=plan.strategy,
                        reason=plan.reason,
                        request_overrides=plan.request_overrides,
                        target_blueprint_id=plan.target_blueprint_id,
                        planner_source=plan.planner_source,
                        run_status=build["result"].run_status,
                        run_error=guard_error,
                        evaluation=evaluation,
                    )
                )
                return self._with_execution_trace(
                    result=ExpertTaskResult(
                        route=current_route,
                        workflow_result=build["result"],
                        exploration_memory=exploration_memory,
                        run_status="failed",
                        run_outputs=build["result"].run_outputs,
                        run_error=guard_error,
                        evaluation=evaluation,
                        quality_gate_passed=False,
                        tuning_attempts=tuning_attempts,
                        feasibility_profile=current_route.feasibility_profile,
                    ),
                    request=request,
                    initial_route=trace_initial_route,
                    final_route=current_route,
                    template_artifact_record_id=template_artifact_record_id,
                    task_execution_run=execution_run,
                )
            execution_run = self._stage_orchestrator.enrich_workflow_result(
                execution_run=execution_run,
                request=current_request,
                route=current_route,
                workflow_result=build["result"],
            )
            evaluation = self._evaluator.evaluate(
                request=current_request,
                route=current_route,
                blueprint=current_blueprint,
                workflow_result=build["result"],
                evaluation_mode="build",
            )
            execution_run = self._stage_orchestrator.apply_quality_evaluation(
                execution_run=execution_run,
                workflow_result=build["result"],
                evaluation=evaluation,
            )
            tuning_attempts.append(
                WorkflowTuningAttempt(
                    round_index=len(tuning_attempts) + 1,
                    strategy=plan.strategy,
                    reason=plan.reason,
                    request_overrides=plan.request_overrides,
                    target_blueprint_id=plan.target_blueprint_id,
                    planner_source=plan.planner_source,
                    run_status=build["result"].run_status,
                    run_error=build["result"].run_error,
                    evaluation=evaluation,
                )
            )

        if not evaluation.passed and request.publish_requires_quality_gate:
            self._record_event(
                event_type="expert.build.rejected",
                payload={
                    "app_name": current_request.app_name,
                    "blueprint_id": current_blueprint.blueprint_id,
                    "run_status": build["result"].run_status,
                    "quality_score": evaluation.score,
                    "quality_passed": evaluation.passed,
                },
            )
            return self._with_execution_trace(
                result=ExpertTaskResult(
                    route=current_route,
                    workflow_result=build["result"],
                    exploration_memory=exploration_memory,
                    run_status="failed",
                    run_outputs=build["result"].run_outputs,
                    run_error=self._quality_gate_error(evaluation, build["result"].run_error),
                    evaluation=evaluation,
                    quality_gate_passed=False,
                    tuning_attempts=tuning_attempts,
                    feasibility_profile=current_route.feasibility_profile,
                ),
                request=request,
                initial_route=trace_initial_route,
                final_route=current_route,
                template_artifact_record_id=template_artifact_record_id,
                task_execution_run=execution_run,
            )

        if request.publish_workflow:
            publish_request = replace(current_request, publish_workflow=True)
            publish_error = self._publish_results(
                request=publish_request,
                route=current_route,
                primary_result=build["result"],
                extra_results=build.get("extra_results") or [],
                blueprint=current_blueprint,
            )
            if publish_error:
                return self._with_execution_trace(
                    result=ExpertTaskResult(
                        route=current_route,
                        workflow_result=build["result"],
                        exploration_memory=exploration_memory,
                        run_status="failed",
                        run_outputs=build["result"].run_outputs,
                        run_error=publish_error,
                        evaluation=evaluation,
                        quality_gate_passed=evaluation.passed,
                        tuning_attempts=tuning_attempts,
                        feasibility_profile=current_route.feasibility_profile,
                    ),
                    request=request,
                    initial_route=trace_initial_route,
                    final_route=current_route,
                    template_artifact_record_id=template_artifact_record_id,
                    task_execution_run=execution_run,
                )

        registered = None
        if build["result"].run_status == "succeeded":
            registered = self._register_artifacts(
                request=current_request,
                route=current_route,
                blueprint=current_blueprint,
                primary_result=build["result"],
                extra_results=build.get("extra_results") or [],
                bound_dataset_ids=build.get("bound_dataset_ids") or [],
                bound_tool_ids=build.get("bound_tool_ids") or [],
                external_service_urls=build.get("external_service_urls") or [],
                recommended_model_profile=current_request.model_profile.strip()
                or current_route.recommended_model_profile,
                evaluation=evaluation,
                feasibility_profile=current_route.feasibility_profile,
            )

        result = ExpertTaskResult(
            route=current_route,
            workflow_result=build["result"],
            exploration_memory=exploration_memory,
            registered_artifact=registered,
            run_status=build["result"].run_status if evaluation.passed else "failed",
            run_outputs=build["result"].run_outputs,
            run_error=build["result"].run_error if evaluation.passed else self._quality_gate_error(evaluation, build["result"].run_error),
            evaluation=evaluation,
            quality_gate_passed=evaluation.passed,
            tuning_attempts=tuning_attempts,
            feasibility_profile=current_route.feasibility_profile,
        )
        self._record_event(
            event_type="expert.build.completed",
            payload={
                "app_name": current_request.app_name,
                "blueprint_id": current_blueprint.blueprint_id,
                "run_status": result.run_status,
                "quality_score": evaluation.score,
                "quality_passed": evaluation.passed,
                "tuning_attempt_count": len(tuning_attempts),
                "registered_artifact_id": None if registered is None else registered.record_id,
                "task_execution_run_status": None if execution_run is None else execution_run.status,
            },
        )
        return self._with_execution_trace(
            result=result,
            request=request,
            initial_route=trace_initial_route,
            final_route=current_route,
            template_artifact_record_id=template_artifact_record_id,
            task_execution_run=execution_run,
        )

    def _build_from_blueprint(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        route: TaskRouteDecision,
    ) -> dict[str, Any]:
        validation_query = request.validation_query.strip() or blueprint.default_validation_query or request.task.strip()
        feasibility_profile = route.feasibility_profile or self._feasibility_profiler.profile(
            request=request,
            exploration_memory=None,
        )
        blockers = self._strategy_guard.build_blockers(
            blueprint=blueprint,
            profile=feasibility_profile,
        )
        model_profile = self._strategy_guard.resolve_model_profile(
            requested_profile=request.model_profile.strip() or route.recommended_model_profile,
            feasibility_profile=feasibility_profile,
            build_strategy=blueprint.build_strategy,
            blueprint_id=blueprint.blueprint_id,
        )
        compile_plan = self._compiler.compile(
            request=request,
            blueprint=blueprint,
            route=route,
            feasibility_profile=feasibility_profile,
        )

        if blockers:
            error = "Infeasible workflow strategy: " + " ".join(blockers)
            return {
                "result": WorkflowSpecResult(
                    app_id="",
                    app_name=request.app_name,
                    mode="workflow",
                    draft_hash="",
                    run_status="failed",
                    run_error=error,
                ),
                "guard_error": error,
                "compile_plan": compile_plan,
            }

        if blueprint.build_strategy == "minimal":
            result = self._minimal_workflow.build_and_validate(
                MinimalWorkflowRequest(
                    app_name=request.app_name,
                    validation_query=validation_query,
                    description=request.description,
                    system_prompt=request.minimal_system_prompt_override or DEFAULT_MINIMAL_SYSTEM_PROMPT,
                    user_prompt_template=request.minimal_user_prompt_template_override or "{{#start.query#}}",
                    model_profile=model_profile,
                    publish=request.publish_workflow,
                    task_profile=feasibility_profile,
                    build_strategy="minimal",
                    target_app_id=request.target_app_id,
                )
            )
            return {"result": self._to_spec_result(result), "compile_plan": compile_plan}

        if blueprint.build_strategy == "http-service":
            result = self._http_workflow.build_and_validate(
                app_name=request.app_name,
                validation_query=validation_query,
                service_url_template=request.service_url_template or "",
                target_app_id=request.target_app_id,
                description=request.description,
                publish=request.publish_workflow,
                model_profile=model_profile,
                synthesize_response=request.synthesize_http_response,
                preferred_language=request.preferred_language,
                response_sections=request.response_sections,
                quality_prompt_suffix=request.quality_prompt_suffix,
                task_profile=feasibility_profile,
            )
            return {
                "result": result,
                "external_service_urls": [request.service_url_template] if request.service_url_template else [],
                "compile_plan": compile_plan,
            }

        if blueprint.build_strategy == "tool":
            result = self._tool_workflow.build_and_validate(
                app_name=request.app_name,
                validation_query=validation_query,
                target_app_id=request.target_app_id,
                provider_id=request.provider_id or "",
                provider_type=request.provider_type or "",
                provider_name=request.provider_name or "",
                tool_name=request.tool_name or "",
                tool_label=request.tool_label or request.tool_name or "tool",
                tool_description=request.tool_description,
                tool_parameters=request.tool_parameters,
                description=request.description,
                publish=request.publish_workflow,
                model_profile=model_profile,
                synthesize_response=request.synthesize_tool_response,
                preferred_language=request.preferred_language,
                response_sections=request.response_sections,
                quality_prompt_suffix=request.quality_prompt_suffix,
                task_profile=feasibility_profile,
            )
            bound_tool = []
            if request.provider_id and request.tool_name:
                bound_tool.append(f"{request.provider_id}::{request.tool_name}")
            return {"result": result, "bound_tool_ids": bound_tool, "compile_plan": compile_plan}

        if blueprint.build_strategy in {"long-text-analysis", "document-grounded-plan"}:
            if self._long_text_workflow is None:
                raise RuntimeError("Long-text workflow service is not configured.")
            normalized_document_text = (request.document_text or "").strip()
            if not normalized_document_text:
                raise RuntimeError("Long-text analysis requires document_text after file normalization.")
            analysis_goal = self._analysis_goal_input(request=request, validation_query=validation_query)
            result = self._long_text_workflow.build_and_validate(
                app_name=request.app_name,
                validation_inputs={
                    "document_text": normalized_document_text,
                    "analysis_goal": analysis_goal,
                },
                target_app_id=request.target_app_id,
                description=request.description,
                publish=request.publish_workflow,
                model_profile=model_profile,
                preferred_language=request.preferred_language,
                response_sections=request.response_sections,
                task_profile=feasibility_profile,
                execution_mode=compile_plan.long_text_execution_mode,
                published_certification_required=compile_plan.published_certification_required,
            )
            return {"result": result, "compile_plan": compile_plan}

        if blueprint.build_strategy in {"knowledge-native", "knowledge-api"}:
            workflow_mode = "native" if blueprint.build_strategy == "knowledge-native" else "api-retrieval"
            retrieval_model = request.knowledge_retrieval_model or None
            if request.dataset_id:
                result = self._knowledge_validation.build_existing_dataset_workflow(
                    app_name=request.app_name,
                    validation_query=validation_query,
                    dataset_id=request.dataset_id,
                    target_app_id=request.target_app_id,
                    retrieval_model=retrieval_model,
                    description=request.description,
                    publish_workflow=request.publish_workflow,
                    workflow_mode=workflow_mode,
                    model_profile=model_profile,
                    answer_prompt_suffix=request.quality_prompt_suffix,
                    query_mode=compile_plan.knowledge_query_mode,
                    published_certification_required=compile_plan.published_certification_required,
                    task_profile=feasibility_profile,
                )
                return {"result": result, "bound_dataset_ids": [request.dataset_id], "compile_plan": compile_plan}

            sample_result = self._knowledge_validation.create_sample_dataset_and_validate(
                sample_path=Path(request.sample_path or ""),
                validation_query=validation_query,
                app_name=request.app_name,
                target_app_id=request.target_app_id,
                description=request.description,
                publish_workflow=request.publish_workflow,
                workflow_mode=workflow_mode,
                model_profile=model_profile,
                retrieval_model_override=retrieval_model,
                answer_prompt_suffix=request.quality_prompt_suffix,
                query_mode=compile_plan.knowledge_query_mode,
                published_certification_required=compile_plan.published_certification_required,
                task_profile=feasibility_profile,
            )
            if sample_result.workflow_result is None:
                raise RuntimeError("Knowledge workflow creation did not return a workflow result.")
            return {
                "result": sample_result.workflow_result,
                "bound_dataset_ids": [sample_result.dataset_id],
                "compile_plan": compile_plan,
            }

        if blueprint.build_strategy == "complex":
            retrieval_model = request.knowledge_retrieval_model or None
            if request.dataset_id:
                result = self._complex_workflow.build_existing_dataset_workflow(
                    app_name=request.app_name,
                    validation_query=validation_query,
                    dataset_id=request.dataset_id,
                    target_app_id=request.target_app_id,
                    retrieval_model=retrieval_model,
                    description=request.description,
                    publish_workflow=request.publish_workflow,
                    external_service_url=request.external_service_url,
                    model_profile=model_profile,
                    response_sections=request.response_sections,
                    quality_prompt_suffix=request.quality_prompt_suffix,
                    stability_mode=compile_plan.complex_stability_mode,
                    published_certification_required=compile_plan.published_certification_required,
                    task_profile=feasibility_profile,
                )
                return {
                    "result": result,
                    "bound_dataset_ids": [request.dataset_id],
                    "bound_tool_ids": ["time::current_time"],
                    "external_service_urls": [request.external_service_url],
                    "compile_plan": compile_plan,
                }

            sample_result = self._complex_workflow.create_sample_dataset_and_validate(
                sample_path=Path(request.sample_path or ""),
                validation_query=validation_query,
                app_name=request.app_name,
                target_app_id=request.target_app_id,
                description=request.description,
                publish_workflow=request.publish_workflow,
                external_service_url=request.external_service_url,
                model_profile=model_profile,
                retrieval_model_override=retrieval_model,
                response_sections=request.response_sections,
                quality_prompt_suffix=request.quality_prompt_suffix,
                stability_mode=compile_plan.complex_stability_mode,
                published_certification_required=compile_plan.published_certification_required,
                task_profile=feasibility_profile,
            )
            return {
                "result": sample_result.workflow_result,
                "bound_dataset_ids": [sample_result.dataset.dataset_id],
                "bound_tool_ids": [f"{sample_result.time_tool_provider_id}::{sample_result.time_tool_name}"],
                "external_service_urls": [sample_result.external_service_url],
                "compile_plan": compile_plan,
            }

        if blueprint.build_strategy == "advanced-suite":
            if request.target_app_id:
                error = (
                    "target_app_id only supports bounded sync into a single existing workflow app draft. "
                    f"Blueprint {blueprint.blueprint_id} creates multiple apps and cannot be synced in place."
                )
                return {
                    "result": WorkflowSpecResult(
                        app_id="",
                        app_name=request.app_name,
                        mode="workflow",
                        draft_hash="",
                        run_status="failed",
                        run_error=error,
                    ),
                    "guard_error": error,
                    "compile_plan": compile_plan,
                }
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
                    "compile_plan": compile_plan,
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
                "compile_plan": compile_plan,
            }

        raise RuntimeError(f"Unsupported blueprint strategy: {blueprint.build_strategy}")

    def _publish_results(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        primary_result: WorkflowSpecResult,
        extra_results: list[WorkflowSpecResult],
        blueprint: CapabilityBlueprint,
    ) -> str | None:
        compile_plan = self._compiler.compile(
            request=request,
            blueprint=blueprint,
            route=route,
            feasibility_profile=route.feasibility_profile,
        )
        validation_query = request.validation_query.strip() or request.task.strip()
        input_contract = self._input_contract_for_blueprint(blueprint=blueprint)
        for result in [primary_result, *extra_results]:
            if not result.app_id or result.published:
                continue
            probe, _ = self._publisher.publish(
                result=result,
                marked_name="v1",
                marked_comment=f"published after expert quality gate via {blueprint.blueprint_id}",
            )
            if probe.status.value == "error":
                return f"Quality gate passed but publish failed for app {result.app_name}: {probe.detail}"
            if compile_plan.published_certification_required:
                certification = self._published_workflows.run(
                    app_id=result.app_id,
                    app_name=result.app_name,
                    mode=result.mode,
                    inputs=self._inputs_for_contract(
                        request=request,
                        input_contract=input_contract,
                        validation_query=validation_query,
                    ),
                    runtime_files=request.runtime_files if input_contract.accepts_runtime_files else None,
                    user="ocde-published-certifier",
                )
                result.published_certified = certification.run_status == "succeeded"
                result.published_certified_at = datetime.now(UTC).isoformat() if result.published_certified else None
                result.published_certification_error = None if result.published_certified else certification.run_error
                if certification.run_status != "succeeded":
                    return (
                        f"Published certification failed for app {result.app_name}: "
                        f"{certification.run_error or 'unknown certification error'}"
                    )
        return None

    def _register_artifacts(
        self,
        *,
        request: ExpertTaskRequest,
        route: TaskRouteDecision,
        blueprint: CapabilityBlueprint,
        primary_result: WorkflowSpecResult,
        extra_results: list[WorkflowSpecResult],
        bound_dataset_ids: list[str],
        bound_tool_ids: list[str],
        external_service_urls: list[str],
        recommended_model_profile: str,
        evaluation: ExpertQualityEvaluation,
        feasibility_profile,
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
                published_certified=result.published_certified,
                published_certified_at=result.published_certified_at,
                published_certification_error=result.published_certification_error,
                created_at=now,
                updated_at=now,
                last_run_status=result.run_status,
                last_run_source=result.run_source,
                last_run_outputs_preview=self._preview_outputs(result.run_outputs),
                last_quality_score=evaluation.score,
                last_quality_gate_passed=evaluation.passed,
                last_quality_summary=evaluation.summary,
                last_quality_checked_at=now,
                preferred_language=request.preferred_language,
                recommended_model_profile=recommended_model_profile,
                planning_source=route.planning_source,
                planning_summary=route.planning_summary,
                intent_tags=route.intent_tags,
                strategy_hints=route.strategy_hints,
                feasibility_signature="" if feasibility_profile is None else feasibility_profile.strategy_signature,
                feasibility_tags=[] if feasibility_profile is None else feasibility_profile.critical_tags(),
                execution_contract_summary=route.execution_contract_summary,
                input_contract=self._input_contract_for_blueprint(blueprint=blueprint),
            )
            record = self._artifact_governor.apply(record)
            self._state.upsert_workflow_artifact(record)
            if registered is None:
                registered = record
        return registered

    def _update_artifact_outcome(
        self,
        *,
        artifact: WorkflowArtifactRecord,
        workflow_result: WorkflowSpecResult,
        evaluation: ExpertQualityEvaluation,
        increment_reuse: bool,
    ) -> WorkflowArtifactRecord:
        updated = WorkflowArtifactRecord.from_mapping(artifact.to_mapping())
        updated.last_run_status = workflow_result.run_status
        updated.last_run_source = workflow_result.run_source
        updated.last_run_outputs_preview = self._preview_outputs(workflow_result.run_outputs)
        updated.last_quality_score = evaluation.score
        updated.last_quality_gate_passed = evaluation.passed
        updated.last_quality_summary = evaluation.summary
        updated.last_quality_checked_at = datetime.now(UTC).isoformat()
        updated = self._artifact_governor.apply(updated)
        self._state.upsert_workflow_artifact(updated)
        if increment_reuse:
            return self._state.increment_reuse(updated.record_id) or updated
        return updated

    def _with_execution_trace(
        self,
        *,
        result: ExpertTaskResult,
        request: ExpertTaskRequest,
        initial_route: TaskRouteDecision | None = None,
        final_route: TaskRouteDecision | None = None,
        template_artifact_record_id: str | None = None,
        task_execution_run: TaskExecutionRun | None = None,
    ) -> ExpertTaskResult:
        normalized_initial_route = initial_route or result.route
        normalized_final_route = final_route or result.route
        result.execution_trace = self._build_execution_trace(
            request=request,
            workflow_result=result.workflow_result,
            initial_route=normalized_initial_route,
            final_route=normalized_final_route,
            tuning_attempts=result.tuning_attempts,
            reused_artifact=result.reused_artifact,
            template_artifact_record_id=template_artifact_record_id,
            task_execution_run=task_execution_run,
        )
        return result

    def _build_execution_trace(
        self,
        *,
        request: ExpertTaskRequest,
        workflow_result: WorkflowSpecResult | None,
        initial_route: TaskRouteDecision,
        final_route: TaskRouteDecision,
        tuning_attempts: list[WorkflowTuningAttempt],
        reused_artifact: WorkflowArtifactRecord | None,
        template_artifact_record_id: str | None,
        task_execution_run: TaskExecutionRun | None = None,
    ) -> ExpertExecutionTrace:
        blueprint_lineage = self._blueprint_lineage(
            initial_route=initial_route,
            final_route=final_route,
            tuning_attempts=tuning_attempts,
        )
        upgrade_step_count = max(0, len(blueprint_lineage) - 1)
        upgrade_applied = upgrade_step_count > 0
        artifact_record_id = template_artifact_record_id or (
            None if reused_artifact is None else reused_artifact.record_id
        ) or initial_route.artifact_record_id or final_route.artifact_record_id
        artifact_usage = "none"
        if template_artifact_record_id:
            artifact_usage = "rebuilt_from_template"
        elif initial_route.action == TASK_ROUTE_REUSE_PUBLISHED or final_route.action == TASK_ROUTE_REUSE_PUBLISHED:
            artifact_usage = "reused_published" if artifact_record_id else "none"

        requested_reference_app_id = (
            None if request.reference_app_id is None else request.reference_app_id.strip() or None
        )
        reference_app_usage = "inspect_only" if requested_reference_app_id else "none"
        requested_target_app_id = (
            None if request.target_app_id is None else request.target_app_id.strip() or None
        )
        if requested_target_app_id is None:
            target_app_usage = "create_new_app"
        elif workflow_result is not None and workflow_result.app_id == requested_target_app_id:
            target_app_usage = "sync_existing_draft"
        elif workflow_result is not None and workflow_result.app_id:
            target_app_usage = "requested_existing_app_not_used"
        elif final_route.action == TASK_ROUTE_REUSE_PUBLISHED:
            target_app_usage = "requested_existing_app_not_used"
        else:
            target_app_usage = "requested_existing_app_not_reached"

        notes: list[str] = []
        if requested_reference_app_id:
            notes.append(
                "reference_app_id was used for block inspection and snapshots only; OCDE did not patch that app in place."
            )
        if requested_target_app_id and target_app_usage == "sync_existing_draft":
            notes.append(
                "target_app_id was used to sync a bounded single-app workflow draft in place instead of creating a new app."
            )
        elif requested_target_app_id:
            notes.append(
                "target_app_id requested a bounded existing-app sync, but execution did not finish by updating that target draft."
            )
        if template_artifact_record_id:
            notes.append(
                "A reusable artifact matched the task, but execution rebuilt a fresh workflow from a bounded blueprint instead of mutating the published app."
            )
        elif artifact_usage == "reused_published":
            notes.append("The published workflow artifact was executed directly.")
        if upgrade_applied:
            notes.append("Automatic blueprint upgrades stayed within declared one-hop guardrails.")

        if upgrade_applied:
            upgrade_summary = f"Applied bounded blueprint upgrade path: {' -> '.join(blueprint_lineage)}."
        else:
            final_blueprint = final_route.blueprint_id or (blueprint_lineage[-1] if blueprint_lineage else None)
            upgrade_summary = (
                f"No automatic blueprint upgrade applied; final blueprint remained {final_blueprint}."
                if final_blueprint
                else "No automatic blueprint upgrade applied."
            )

        return ExpertExecutionTrace(
            execution_mode=self._execution_mode(
                initial_action=initial_route.action,
                final_action=final_route.action,
                artifact_record_id=artifact_record_id,
                template_artifact_record_id=template_artifact_record_id,
            ),
            initial_action=initial_route.action,
            final_action=final_route.action,
            initial_blueprint_id=initial_route.blueprint_id,
            final_blueprint_id=final_route.blueprint_id or (blueprint_lineage[-1] if blueprint_lineage else None),
            blueprint_lineage=blueprint_lineage,
            upgrade_applied=upgrade_applied,
            upgrade_step_count=upgrade_step_count,
            artifact_record_id=artifact_record_id,
            artifact_usage=artifact_usage,
            requested_reference_app_id=requested_reference_app_id,
            reference_app_usage=reference_app_usage,
            requested_target_app_id=requested_target_app_id,
            target_app_usage=target_app_usage,
            upgrade_summary=upgrade_summary,
            notes=notes,
            task_execution_plan=final_route.task_execution_plan,
            task_execution_run=task_execution_run,
        )

    @staticmethod
    def _blueprint_lineage(
        *,
        initial_route: TaskRouteDecision,
        final_route: TaskRouteDecision,
        tuning_attempts: list[WorkflowTuningAttempt],
    ) -> list[str]:
        lineage: list[str] = []

        def append_blueprint(blueprint_id: str | None) -> None:
            normalized = (blueprint_id or "").strip()
            if normalized and normalized not in lineage:
                lineage.append(normalized)

        append_blueprint(initial_route.blueprint_id)
        for item in tuning_attempts:
            if ExpertTaskExecutorService._tuning_attempt_applied(item):
                append_blueprint(item.target_blueprint_id)
        append_blueprint(final_route.blueprint_id)
        return lineage

    @staticmethod
    def _tuning_attempt_applied(item: WorkflowTuningAttempt) -> bool:
        if not item.target_blueprint_id:
            return False
        if (item.run_status or "").strip().lower() == "skipped":
            return False
        error = (item.run_error or "").strip().lower()
        if "tuning blueprint" in error and "was not found" in error:
            return False
        if "introduces missing inputs" in error:
            return False
        return True

    @staticmethod
    def _execution_mode(
        *,
        initial_action: str,
        final_action: str,
        artifact_record_id: str | None,
        template_artifact_record_id: str | None,
    ) -> str:
        if template_artifact_record_id:
            return "rebuild_from_reusable_artifact"
        if initial_action == TASK_ROUTE_REUSE_PUBLISHED and final_action == TASK_ROUTE_REUSE_PUBLISHED and artifact_record_id:
            return "reuse_published_workflow"
        if final_action == TASK_ROUTE_BUILD_BLUEPRINT:
            return "build_from_blueprint"
        if final_action == TASK_ROUTE_MISSING_INPUTS:
            return "blocked_missing_inputs"
        if final_action == TASK_ROUTE_NO_MATCH:
            return "no_match"
        return final_action or "unknown"

    def _record_event(self, *, event_type: str, payload: dict[str, Any]) -> None:
        if self._observability is None:
            return
        self._observability.try_record_event(event_type=event_type, payload=payload)

    @staticmethod
    def _reuse_inputs(
        *,
        request: ExpertTaskRequest,
        artifact: WorkflowArtifactRecord,
        validation_query: str,
    ) -> dict[str, object]:
        return ExpertTaskExecutorService._inputs_for_contract(
            request=request,
            input_contract=artifact.input_contract,
            validation_query=validation_query,
        )

    @staticmethod
    def _analysis_goal_input(*, request: ExpertTaskRequest, validation_query: str) -> str:
        task_text = request.task.strip()
        query_text = validation_query.strip()
        if task_text and query_text and task_text != query_text:
            return f"{task_text}\n\n验收口径：{query_text}"
        return task_text or query_text

    @staticmethod
    def _inputs_for_contract(
        *,
        request: ExpertTaskRequest,
        input_contract: WorkflowInputContract,
        validation_query: str,
    ) -> dict[str, object]:
        accepted_inputs = set(input_contract.accepted_inputs)
        if "document_text" in accepted_inputs:
            return {
                "document_text": (request.document_text or "").strip(),
                "analysis_goal": ExpertTaskExecutorService._analysis_goal_input(
                    request=request,
                    validation_query=validation_query,
                ),
            }
        if accepted_inputs:
            inputs: dict[str, object] = {}
            if "query" in accepted_inputs:
                inputs["query"] = validation_query
            if "analysis_goal" in accepted_inputs:
                inputs["analysis_goal"] = ExpertTaskExecutorService._analysis_goal_input(
                    request=request,
                    validation_query=validation_query,
                )
            return inputs or {"query": validation_query}
        return {"query": validation_query}

    @staticmethod
    def _input_contract_for_blueprint(*, blueprint: CapabilityBlueprint) -> WorkflowInputContract:
        if blueprint.build_strategy in {"long-text-analysis", "document-grounded-plan"}:
            return WorkflowInputContract(
                accepted_inputs=["document_text", "analysis_goal"],
                accepts_runtime_files=False,
                supported_file_kinds=[
                    FILE_KIND_TEXT,
                    FILE_KIND_CODE,
                    FILE_KIND_DOCUMENT,
                    FILE_KIND_SPREADSHEET,
                ],
                runtime_file_mode=RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT,
                reusable_with_new_file_inputs=True,
                notes=["Normalized document text can be reused across new uploaded files."],
            )
        if blueprint.build_strategy in {"knowledge-native", "knowledge-api", "complex", "advanced-suite"}:
            return WorkflowInputContract(
                accepted_inputs=["query"],
                accepts_runtime_files=False,
                supported_file_kinds=[FILE_KIND_DOCUMENT],
                runtime_file_mode=RUNTIME_FILE_MODE_DATASET_BOUND,
                reusable_with_new_file_inputs=True,
                notes=[
                    "This workflow is bound to a dataset at execution time.",
                    "A new uploaded knowledge source can be rebound by reusing the artifact as a template.",
                ],
            )
        return WorkflowInputContract(
            accepted_inputs=["query"],
            accepts_runtime_files=False,
            supported_file_kinds=[],
            runtime_file_mode=RUNTIME_FILE_MODE_NONE,
            reusable_with_new_file_inputs=True,
        )

    @staticmethod
    def _find_blueprint(blueprint_id: str, blueprints: list[CapabilityBlueprint]) -> CapabilityBlueprint | None:
        return next((item for item in blueprints if item.blueprint_id == blueprint_id), None)

    @staticmethod
    def _hydrate_rebuild_request(
        *,
        request: ExpertTaskRequest,
        artifact: WorkflowArtifactRecord,
    ) -> ExpertTaskRequest:
        dataset_id = request.dataset_id
        if dataset_id is None and not request.sample_path:
            dataset_id = next(iter(artifact.bound_dataset_ids), None)
        service_url_template = request.service_url_template or next(iter(artifact.external_service_urls), None)

        provider_id = request.provider_id
        tool_name = request.tool_name
        if artifact.bound_tool_ids and (not provider_id or not tool_name):
            provider_hint, tool_hint = ExpertTaskExecutorService._parse_bound_tool_id(artifact.bound_tool_ids[0])
            provider_id = provider_id or provider_hint
            tool_name = tool_name or tool_hint

        return replace(
            request,
            prefer_reuse=False,
            dataset_id=dataset_id,
            service_url_template=service_url_template,
            provider_id=provider_id,
            tool_name=tool_name,
        )

    @staticmethod
    def _should_rebind_dataset_for_uploaded_sample(
        *,
        request: ExpertTaskRequest,
        artifact: WorkflowArtifactRecord,
        blueprint: CapabilityBlueprint | None,
    ) -> bool:
        if request.dataset_id or not request.sample_path:
            return False
        if artifact.input_contract.runtime_file_mode != RUNTIME_FILE_MODE_DATASET_BOUND:
            return False
        if artifact.input_contract.reusable_with_new_file_inputs:
            return True
        normalized_strategy = (
            (None if blueprint is None else blueprint.build_strategy)
            or artifact.scenario
            or ""
        ).strip().lower()
        return normalized_strategy in {"knowledge-native", "knowledge-api", "complex", "advanced-suite"}

    @staticmethod
    def _missing_blueprint_inputs(
        *,
        blueprint: CapabilityBlueprint,
        request: ExpertTaskRequest,
    ) -> list[str]:
        missing: list[str] = []
        for item in blueprint.required_inputs:
            if item == "knowledge_source":
                if not (request.sample_path or request.dataset_id):
                    missing.append(item)
            elif item == "document_source":
                if not request.document_text:
                    missing.append(item)
            elif item == "service_url_template":
                if not request.service_url_template:
                    missing.append(item)
            elif item == "tool_definition":
                required = (request.provider_id, request.provider_type, request.provider_name, request.tool_name)
                if not all(required):
                    missing.append(item)
            else:
                missing.append(item)
        return missing

    @staticmethod
    def _parse_bound_tool_id(value: str) -> tuple[str | None, str | None]:
        provider_id, _, tool_name = value.partition("::")
        normalized_provider = provider_id.strip() or None
        normalized_tool = tool_name.strip() or None
        return normalized_provider, normalized_tool

    @staticmethod
    def _quality_gate_error(evaluation: ExpertQualityEvaluation, existing_error: str | None) -> str:
        root_cause = (
            None
            if evaluation.failure_attribution is None
            else evaluation.failure_attribution.root_cause_summary.strip() or None
        )
        details = [f"Quality gate failed: {evaluation.summary}"]
        if root_cause:
            details.append(f"Root cause: {root_cause}")
        if existing_error:
            details.append(existing_error)
        return " | ".join(details)

    @staticmethod
    def _should_continue_tuning(*, request: ExpertTaskRequest, evaluation: ExpertQualityEvaluation) -> bool:
        review = evaluation.openclaw_review
        if review is None or not review.used or review.error is None:
            return True
        if evaluation.score < request.quality_threshold:
            return True
        return any(not signal.passed for signal in evaluation.signals)

    @staticmethod
    def _combine_suite_result(suite) -> WorkflowSpecResult:
        iteration_output = suite.iteration_workflow.workflow_result.run_outputs
        loop_output = suite.loop_workflow.workflow_result.run_outputs
        native_output = suite.native_knowledge_workflow.workflow_result.run_outputs
        iteration_items = ExpertTaskExecutorService._suite_iteration_items(iteration_output)
        loop_value = ExpertTaskExecutorService._suite_loop_value(loop_output)
        evidence = ExpertTaskExecutorService._suite_evidence_records(native_output)
        codename = ExpertTaskExecutorService._suite_project_codename(native_output, evidence)
        text = ExpertTaskExecutorService._suite_summary_text(
            codename=codename,
            iteration_items=iteration_items,
            loop_value=loop_value,
            evidence=evidence,
        )
        outputs = {
            "text": text,
            "structured_output": {
                "project_codename": codename,
                "iteration_output_items": iteration_items,
                "loop_output_value": loop_value,
                "evidence": evidence,
            },
            "iteration": {
                "items": iteration_items,
                "summary": (
                    "迭代节点会逐项处理输入数组，当前输出为："
                    + ("、".join(iteration_items) if iteration_items else "未获取到迭代结果。")
                ),
            },
            "loop": {
                "num": loop_value,
                "summary": (
                    f"循环节点会持续更新 num 变量直到满足结束条件，当前最终输出为：{loop_value}。"
                    if loop_value is not None
                    else "未获取到循环节点的最终数值输出。"
                ),
            },
            "native_knowledge": {
                "project_codename": codename,
                "summary": (
                    f"知识库检索确认项目代号为 {codename}。"
                    if codename
                    else "知识库检索已执行，但未能从结果中稳定提取项目代号。"
                ),
                "evidence": evidence,
            },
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
    def _suite_iteration_items(payload: dict[str, Any]) -> list[str]:
        items = payload.get("items")
        if isinstance(items, list):
            normalized = [str(item).strip() for item in items if str(item).strip()]
            if normalized:
                return normalized
        text = payload.get("text")
        if isinstance(text, str) and text.strip():
            return [text.strip()]
        return []

    @staticmethod
    def _suite_loop_value(payload: dict[str, Any]) -> int | float | str | None:
        value = payload.get("num")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip():
            return value.strip()
        return None

    @classmethod
    def _suite_evidence_records(cls, payload: dict[str, Any]) -> list[dict[str, str]]:
        records: list[dict[str, str]] = []
        seen: set[tuple[str, str, str]] = set()

        def visit(value: Any) -> None:
            if isinstance(value, dict):
                record = cls._suite_evidence_record(value)
                if record is not None:
                    key = (
                        record.get("document", ""),
                        record.get("segment_id", ""),
                        record.get("snippet", ""),
                    )
                    if key not in seen:
                        seen.add(key)
                        records.append(record)
                for child in value.values():
                    visit(child)
            elif isinstance(value, list):
                for item in value:
                    visit(item)

        visit(payload)
        return records[:2]

    @staticmethod
    def _suite_evidence_record(payload: dict[str, Any]) -> dict[str, str] | None:
        document = str(
            payload.get("document_name")
            or payload.get("document")
            or payload.get("name")
            or payload.get("title")
            or ""
        ).strip()
        segment_id = str(payload.get("segment_id") or payload.get("segmentId") or "").strip()
        snippet = ""
        for key in ("content", "snippet", "text", "answer", "result", "output"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                snippet = re.sub(r"\s+", " ", value).strip()
                break
        snippet = snippet[:180]
        if not (document or segment_id or snippet):
            return None
        return {
            "document": document,
            "segment_id": segment_id,
            "snippet": snippet,
        }

    @classmethod
    def _suite_project_codename(
        cls,
        payload: dict[str, Any],
        evidence: list[dict[str, str]],
    ) -> str | None:
        patterns = (
            re.compile(r"(?:项目代号|代号)\s*[:：]\s*([A-Za-z0-9_-]{2,})", re.IGNORECASE),
            re.compile(r"(?:project codename|codename)\s*[:：]\s*([A-Za-z0-9_-]{2,})", re.IGNORECASE),
            re.compile(r"回答[“\"']?([A-Za-z0-9_-]{2,})[”\"']?", re.IGNORECASE),
        )
        texts = cls._suite_text_fragments(payload)
        texts.extend(item.get("snippet", "") for item in evidence if item.get("snippet"))
        for text in texts:
            for pattern in patterns:
                match = pattern.search(text)
                if match:
                    return match.group(1)
        return None

    @classmethod
    def _suite_text_fragments(cls, payload: Any) -> list[str]:
        parts: list[str] = []

        def visit(value: Any) -> None:
            if isinstance(value, str) and value.strip():
                parts.append(value.strip())
                return
            if isinstance(value, dict):
                for child in value.values():
                    visit(child)
                return
            if isinstance(value, list):
                for item in value:
                    visit(item)

        visit(payload)
        deduped: list[str] = []
        seen: set[str] = set()
        for item in parts:
            if item not in seen:
                seen.add(item)
                deduped.append(item)
        return deduped

    @staticmethod
    def _suite_summary_text(
        *,
        codename: str | None,
        iteration_items: list[str],
        loop_value: int | float | str | None,
        evidence: list[dict[str, str]],
    ) -> str:
        evidence_lines = []
        for item in evidence:
            detail = item.get("document", "") or "unknown-document"
            if item.get("segment_id"):
                detail = f"{detail} (segment_id: {item['segment_id']})"
            snippet = item.get("snippet", "")
            if snippet:
                detail = f"{detail}: {snippet}"
            evidence_lines.append(detail)
        if not evidence_lines:
            evidence_lines.append("未提取到可展示的知识库引用证据。")
        return "\n\n".join(
            [
                f"项目代号：{codename or '未从知识库检索结果中明确提取。'}",
                (
                    "迭代节点输出说明：迭代节点会逐项处理输入数组，当前输出为："
                    + ("、".join(iteration_items) if iteration_items else "未获取到迭代结果。")
                ),
                (
                    f"循环节点输出说明：循环节点会持续更新 num 变量直到满足结束条件，当前最终输出为：{loop_value}。"
                    if loop_value is not None
                    else "循环节点输出说明：未获取到循环节点的最终数值输出。"
                ),
                "引用证据：\n" + "\n".join(evidence_lines),
            ]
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
