from openclaw_dify_expert_agent.application.services.workflow_graph_compiler import (
    WorkflowGraphCompilerService,
)
from openclaw_dify_expert_agent.domain.expert import CapabilityBlueprint, ExpertTaskRequest, TaskRouteDecision
from openclaw_dify_expert_agent.domain.feasibility import (
    RISK_LEVEL_HIGH,
    TaskFeasibilityProfile,
)


def test_compiler_selects_direct_mode_for_small_long_text() -> None:
    compiler = WorkflowGraphCompilerService()

    plan = compiler.compile(
        request=ExpertTaskRequest(task="Analyze the uploaded document.", app_name="long-text"),
        blueprint=CapabilityBlueprint(
            blueprint_id="long-text-analysis-zh",
            title="long-text",
            summary="long-text",
            scenario="long-text",
            build_strategy="long-text-analysis",
        ),
        route=TaskRouteDecision(action="build_from_blueprint", reason="build"),
        feasibility_profile=TaskFeasibilityProfile(
            estimated_source_tokens=2400,
            small_model_direct_answer_allowed=True,
        ),
    )

    assert plan.long_text_execution_mode == "direct"


def test_compiler_selects_chunked_mode_for_large_long_text() -> None:
    compiler = WorkflowGraphCompilerService()

    plan = compiler.compile(
        request=ExpertTaskRequest(task="Analyze the uploaded document.", app_name="long-text"),
        blueprint=CapabilityBlueprint(
            blueprint_id="long-text-analysis-zh",
            title="long-text",
            summary="long-text",
            scenario="long-text",
            build_strategy="long-text-analysis",
        ),
        route=TaskRouteDecision(action="build_from_blueprint", reason="build"),
        feasibility_profile=TaskFeasibilityProfile(
            estimated_source_tokens=18000,
            requires_chunking=True,
            requires_iteration=True,
            small_model_direct_answer_allowed=False,
        ),
    )

    assert plan.long_text_execution_mode == "chunked_reduce"


def test_compiler_selects_long_text_execution_mode_for_document_grounded_plan() -> None:
    compiler = WorkflowGraphCompilerService()

    plan = compiler.compile(
        request=ExpertTaskRequest(task="Generate a document-grounded handover plan.", app_name="document-plan"),
        blueprint=CapabilityBlueprint(
            blueprint_id="document-grounded-plan-zh",
            title="document-plan",
            summary="document-plan",
            scenario="document-grounded-plan",
            build_strategy="document-grounded-plan",
        ),
        route=TaskRouteDecision(action="build_from_blueprint", reason="build"),
        feasibility_profile=TaskFeasibilityProfile(
            estimated_source_tokens=16000,
            requires_chunking=True,
            requires_iteration=True,
            small_model_direct_answer_allowed=False,
        ),
    )

    assert plan.long_text_execution_mode == "chunked_reduce"


def test_compiler_expands_knowledge_queries_for_grounded_tasks() -> None:
    compiler = WorkflowGraphCompilerService()

    plan = compiler.compile(
        request=ExpertTaskRequest(
            task="Answer with grounded evidence.",
            app_name="knowledge",
            publish_workflow=False,
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="knowledge-api-zh",
            title="knowledge",
            summary="knowledge",
            scenario="knowledge",
            build_strategy="knowledge-api",
        ),
        route=TaskRouteDecision(
            action="build_from_blueprint",
            reason="build",
            strategy_hints=["multi-query-retrieval"],
        ),
        feasibility_profile=TaskFeasibilityProfile(
            risk_level=RISK_LEVEL_HIGH,
            requires_grounding=True,
            requires_verification=True,
        ),
    )

    assert plan.knowledge_query_mode == "expanded_query"


def test_compiler_requires_published_certification_for_complex_published_workflows() -> None:
    compiler = WorkflowGraphCompilerService()

    plan = compiler.compile(
        request=ExpertTaskRequest(
            task="Build a stable reusable complex workflow.",
            app_name="complex",
            publish_workflow=True,
        ),
        blueprint=CapabilityBlueprint(
            blueprint_id="complex-capability-zh",
            title="complex",
            summary="complex",
            scenario="complex",
            build_strategy="complex",
        ),
        route=TaskRouteDecision(action="build_from_blueprint", reason="build"),
        feasibility_profile=TaskFeasibilityProfile(
            requires_verification=True,
            requires_side_effect_execution=True,
        ),
    )

    assert plan.published_certification_required is True
    assert plan.complex_stability_mode == "stability_certified"
