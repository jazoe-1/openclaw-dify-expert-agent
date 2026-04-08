from __future__ import annotations

from openclaw_dify_expert_agent.domain.expert import CapabilityBlueprint, ExpertTaskRequest, TaskRouteDecision
from openclaw_dify_expert_agent.domain.feasibility import RISK_LEVEL_HIGH, TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.workflow_compile import (
    COMPLEX_STABILITY_CERTIFIED,
    COMPLEX_STABILITY_STANDARD,
    KNOWLEDGE_QUERY_MODE_AUTO,
    KNOWLEDGE_QUERY_MODE_EXPANDED,
    KNOWLEDGE_QUERY_MODE_SINGLE,
    LONG_TEXT_EXECUTION_AUTO,
    LONG_TEXT_EXECUTION_CHUNKED_REDUCE,
    LONG_TEXT_EXECUTION_DIRECT,
    WorkflowCompilePlan,
)


class WorkflowGraphCompilerService:
    DIRECT_LONG_TEXT_MAX_SOURCE_TOKENS = 6000
    EXPANDED_QUERY_TOP_K_THRESHOLD = 5

    def compile(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        route: TaskRouteDecision | None = None,
        feasibility_profile: TaskFeasibilityProfile | None = None,
    ) -> WorkflowCompilePlan:
        profile = feasibility_profile or route.feasibility_profile if route is not None else None
        if profile is None:
            profile = TaskFeasibilityProfile()

        long_text_execution_mode, long_text_notes = self._long_text_execution_mode(
            request=request,
            blueprint=blueprint,
            profile=profile,
        )
        knowledge_query_mode, knowledge_notes = self._knowledge_query_mode(
            request=request,
            blueprint=blueprint,
            route=route,
            profile=profile,
        )
        published_certification_required, stability_mode, certification_notes = self._published_certification_mode(
            request=request,
            blueprint=blueprint,
            route=route,
            profile=profile,
        )

        notes = [*long_text_notes, *knowledge_notes, *certification_notes]
        return WorkflowCompilePlan(
            blueprint_id=blueprint.blueprint_id,
            build_strategy=blueprint.build_strategy,
            long_text_execution_mode=long_text_execution_mode,
            knowledge_query_mode=knowledge_query_mode,
            complex_stability_mode=stability_mode,
            published_certification_required=published_certification_required,
            notes=notes,
            metadata={
                "feasibility_signature": profile.strategy_signature,
                "route_planning_source": None if route is None else route.planning_source,
            },
        )

    def _long_text_execution_mode(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        profile: TaskFeasibilityProfile,
    ) -> tuple[str, list[str]]:
        if blueprint.build_strategy not in {"long-text-analysis", "document-grounded-plan"}:
            return LONG_TEXT_EXECUTION_AUTO, []

        requested = (request.long_text_execution_mode or "").strip().lower()
        if requested in {LONG_TEXT_EXECUTION_DIRECT, LONG_TEXT_EXECUTION_CHUNKED_REDUCE}:
            return requested, [f"long-text mode forced by request override: {requested}"]

        if (
            profile.requires_chunking
            or profile.requires_iteration
            or profile.estimated_source_tokens >= self.DIRECT_LONG_TEXT_MAX_SOURCE_TOKENS
            or not profile.small_model_direct_answer_allowed
        ):
            return LONG_TEXT_EXECUTION_CHUNKED_REDUCE, [
                "long-text mode selected as chunked_reduce because the workload exceeds safe direct processing.",
            ]

        return LONG_TEXT_EXECUTION_DIRECT, [
            "long-text mode selected as direct because the document stays within the safe direct-processing envelope.",
        ]

    def _knowledge_query_mode(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        route: TaskRouteDecision | None,
        profile: TaskFeasibilityProfile,
    ) -> tuple[str, list[str]]:
        if blueprint.build_strategy not in {"knowledge-native", "knowledge-api"}:
            return KNOWLEDGE_QUERY_MODE_AUTO, []

        requested = (request.knowledge_query_mode or "").strip().lower()
        if requested in {KNOWLEDGE_QUERY_MODE_SINGLE, KNOWLEDGE_QUERY_MODE_EXPANDED}:
            return requested, [f"knowledge query mode forced by request override: {requested}"]

        retrieval_top_k = request.knowledge_retrieval_model.get("top_k")
        try:
            normalized_top_k = int(retrieval_top_k)
        except (TypeError, ValueError):
            normalized_top_k = 0

        route_hints = {item.strip().lower() for item in (route.strategy_hints if route is not None else []) if item.strip()}
        if (
            profile.requires_grounding
            or profile.requires_verification
            or profile.requires_structured_output
            or profile.risk_level == RISK_LEVEL_HIGH
            or normalized_top_k >= self.EXPANDED_QUERY_TOP_K_THRESHOLD
            or {"query-expansion", "multi-query-retrieval", "grounding-heavy"} & route_hints
        ):
            return KNOWLEDGE_QUERY_MODE_EXPANDED, [
                "knowledge query mode selected as expanded_query to improve grounding and recall before answer synthesis.",
            ]

        return KNOWLEDGE_QUERY_MODE_SINGLE, [
            "knowledge query mode selected as single_query because the task does not require retrieval expansion.",
        ]

    def _published_certification_mode(
        self,
        *,
        request: ExpertTaskRequest,
        blueprint: CapabilityBlueprint,
        route: TaskRouteDecision | None,
        profile: TaskFeasibilityProfile,
    ) -> tuple[bool, str, list[str]]:
        if request.published_certification_required is not None:
            required = bool(request.published_certification_required)
            return (
                required,
                COMPLEX_STABILITY_CERTIFIED if required else COMPLEX_STABILITY_STANDARD,
                [f"published certification forced by request override: {required}"],
            )

        route_hints = {item.strip().lower() for item in (route.strategy_hints if route is not None else []) if item.strip()}
        required = False
        if blueprint.build_strategy in {"complex", "advanced-suite"}:
            required = bool(
                request.publish_workflow
                or profile.requires_verification
                or profile.requires_side_effect_execution
                or {"published-certification", "stable-published-runtime"} & route_hints
            )
        elif blueprint.build_strategy in {"knowledge-api", "http-service", "tool"}:
            required = bool(
                request.publish_workflow
                and (
                    profile.requires_verification
                    or profile.requires_side_effect_execution
                    or profile.risk_level == RISK_LEVEL_HIGH
                )
            )

        notes = []
        if required:
            notes.append("published certification enabled because the workflow will be reused as a stable asset.")
        return (
            required,
            COMPLEX_STABILITY_CERTIFIED if required else COMPLEX_STABILITY_STANDARD,
            notes,
        )
