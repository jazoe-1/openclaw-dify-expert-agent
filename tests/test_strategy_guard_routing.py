from openclaw_dify_expert_agent.application.services.strategy_guard import StrategyGuardService
from openclaw_dify_expert_agent.application.services.task_router import TaskRouterService
from openclaw_dify_expert_agent.domain.expert import (
    ExplorationStrategyPlan,
    TASK_ROUTE_BUILD_BLUEPRINT,
    TASK_ROUTE_MISSING_INPUTS,
    CapabilityBlueprint,
    ExpertTaskRequest,
    WorkflowArtifactRecord,
)
from openclaw_dify_expert_agent.domain.feasibility import TaskFeasibilityProfile
from openclaw_dify_expert_agent.domain.runtime_inputs import (
    RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT,
    WorkflowInputContract,
)


def _blueprint(
    blueprint_id: str,
    *,
    build_strategy: str,
    required_inputs: list[str],
    required_capabilities: list[str],
) -> CapabilityBlueprint:
    return CapabilityBlueprint(
        blueprint_id=blueprint_id,
        title=blueprint_id,
        summary=blueprint_id,
        scenario=build_strategy,
        build_strategy=build_strategy,
        route_keywords=[],
        required_inputs=required_inputs,
        required_capabilities=required_capabilities,
    )


def test_router_avoids_minimal_blueprint_for_long_context_task() -> None:
    router = TaskRouterService()
    route = router.route(
        request=ExpertTaskRequest(
            task="Analyze a batch of long documents with hundreds of thousands of tokens and provide evidence.",
            app_name="route",
            workflow_mode="api-retrieval",
        ),
        blueprints=[
            _blueprint(
                "minimal-chat-zh",
                build_strategy="minimal",
                required_inputs=[],
                required_capabilities=["llm"],
            ),
            _blueprint(
                "knowledge-api-zh",
                build_strategy="knowledge-api",
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "http-service"],
            ),
        ],
        workflow_artifacts=[],
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_MISSING_INPUTS
    assert route.blueprint_id == "knowledge-api-zh"
    assert route.feasibility_profile is not None
    assert route.feasibility_profile.requires_chunking is True


def test_router_does_not_reuse_minimal_artifact_for_long_context_task() -> None:
    router = TaskRouterService()
    route = router.route(
        request=ExpertTaskRequest(
            task="Analyze a batch of long documents with hundreds of thousands of tokens and provide evidence.",
            app_name="route",
            dataset_id="dataset-1",
            workflow_mode="api-retrieval",
        ),
        blueprints=[
            _blueprint(
                "minimal-chat-zh",
                build_strategy="minimal",
                required_inputs=[],
                required_capabilities=["llm"],
            ),
            _blueprint(
                "knowledge-api-zh",
                build_strategy="knowledge-api",
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "http-service"],
            ),
        ],
        workflow_artifacts=[
            WorkflowArtifactRecord(
                record_id="minimal-app",
                blueprint_id="minimal-chat-zh",
                scenario="minimal",
                app_id="app-1",
                app_name="Minimal Reuse",
                mode="workflow",
                validation_query="q",
                capabilities=["llm"],
                published=True,
            )
        ],
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "knowledge-api-zh"


def test_router_prefers_complex_blueprint_for_verification_and_execution_task() -> None:
    router = TaskRouterService()
    route = router.route(
        request=ExpertTaskRequest(
            task="Verify a batch of records, extract JSON fields, and call an API to update status.",
            app_name="route",
            service_url_template="https://example.com/{{query}}",
        ),
        blueprints=[
            _blueprint(
                "minimal-chat-zh",
                build_strategy="minimal",
                required_inputs=[],
                required_capabilities=["llm"],
            ),
            _blueprint(
                "complex-capability-zh",
                build_strategy="complex",
                required_inputs=[],
                required_capabilities=["knowledge-base", "http-service", "llm-review"],
            ),
            _blueprint(
                "http-service-probe",
                build_strategy="http-service",
                required_inputs=["service_url_template"],
                required_capabilities=["http-service"],
            ),
        ],
        workflow_artifacts=[],
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "complex-capability-zh"
    assert route.feasibility_profile is not None
    assert route.feasibility_profile.requires_verification is True


def test_strategy_guard_blocks_overbuilt_advanced_suite_on_first_route_but_allows_tuning_upgrade() -> None:
    guard = StrategyGuardService()
    blueprint = _blueprint(
        "advanced-node-suite-zh",
        build_strategy="advanced-suite",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base", "iteration", "loop", "llm-review"],
    )
    profile = TaskFeasibilityProfile(
        requires_retrieval=True,
        requires_grounding=True,
    )

    assert guard.is_blueprint_feasible(blueprint=blueprint, profile=profile) is False
    assert guard.is_blueprint_upgrade_feasible(blueprint=blueprint, profile=profile) is True


def test_strategy_guard_allows_only_declared_one_hop_upgrade_paths() -> None:
    guard = StrategyGuardService()
    current = _blueprint(
        "knowledge-api-zh",
        build_strategy="knowledge-api",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base", "http-service"],
    )
    allowed = _blueprint(
        "advanced-node-suite-zh",
        build_strategy="advanced-suite",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base", "iteration", "loop"],
    )
    unrelated = _blueprint(
        "long-text-analysis-zh",
        build_strategy="long-text-analysis",
        required_inputs=["document_source"],
        required_capabilities=["iteration", "llm"],
    )
    profile = TaskFeasibilityProfile(
        requires_grounding=True,
        requires_verification=True,
        requires_iteration=True,
    )

    assert guard.is_blueprint_upgrade_allowed(
        current_blueprint=current,
        candidate_blueprint=allowed,
        profile=profile,
    ) is True
    assert guard.is_blueprint_upgrade_allowed(
        current_blueprint=current,
        candidate_blueprint=unrelated,
        profile=profile,
    ) is False


def test_strategy_guard_rejects_downgrade_even_when_candidate_is_feasible() -> None:
    guard = StrategyGuardService()
    current = _blueprint(
        "advanced-node-suite-zh",
        build_strategy="advanced-suite",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base", "iteration", "loop"],
    )
    downgrade = _blueprint(
        "knowledge-api-zh",
        build_strategy="knowledge-api",
        required_inputs=["knowledge_source"],
        required_capabilities=["knowledge-base", "http-service"],
    )
    profile = TaskFeasibilityProfile(
        requires_grounding=True,
        requires_verification=True,
    )

    assert guard.is_blueprint_upgrade_allowed(
        current_blueprint=current,
        candidate_blueprint=downgrade,
        profile=profile,
    ) is False


def test_strategy_guard_aligns_plan_build_strategy_with_preferred_blueprint() -> None:
    guard = StrategyGuardService()
    blueprint = _blueprint(
        "document-grounded-plan-zh",
        build_strategy="document-grounded-plan",
        required_inputs=["document_source"],
        required_capabilities=["iteration", "llm"],
    )

    plan = guard.harden_plan(
        plan=ExplorationStrategyPlan(
            preferred_blueprint_id="document-grounded-plan-zh",
            preferred_build_strategy="minimal",
        ),
        profile=TaskFeasibilityProfile(
            requires_grounding=True,
            requires_verification=True,
            requires_structured_output=True,
        ),
        blueprints=[blueprint],
    )

    assert plan is not None
    assert plan.preferred_build_strategy == "document-grounded-plan"
def test_strategy_guard_allows_long_text_artifact_with_contract_based_verification() -> None:
    guard = StrategyGuardService()
    blueprint = _blueprint(
        "long-text-analysis-zh",
        build_strategy="long-text-analysis",
        required_inputs=["document_source"],
        required_capabilities=["iteration", "llm"],
    )
    artifact = WorkflowArtifactRecord(
        record_id="long-text-artifact",
        blueprint_id="long-text-analysis-zh",
        scenario="long-text-analysis",
        app_id="app-1",
        app_name="Long Text Workflow",
        mode="workflow",
        validation_query="query",
        capabilities=["iteration", "llm"],
        published=True,
        feasibility_tags=[
            "scale:small",
            "grounding-required",
            "verification-required",
            "structured-output-required",
        ],
        input_contract=WorkflowInputContract(
            accepted_inputs=["document_text", "analysis_goal"],
            runtime_file_mode=RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT,
            reusable_with_new_file_inputs=True,
        ),
    )

    assert guard.is_artifact_feasible(
        artifact=artifact,
        blueprints=[blueprint],
        profile=TaskFeasibilityProfile(
            workload_scale="small",
            requires_grounding=True,
            requires_verification=True,
            requires_structured_output=True,
        ),
    ) is True
