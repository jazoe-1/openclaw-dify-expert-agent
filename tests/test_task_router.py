from openclaw_dify_expert_agent.application.services.task_router import TaskRouterService
from openclaw_dify_expert_agent.domain.expert import (
    MODEL_PROFILE_BALANCED_TEXT,
    CapabilityBlueprint,
    ExpertTaskRequest,
    ExplorationMemory,
    WorkflowArtifactRecord,
    TASK_ROUTE_BUILD_BLUEPRINT,
    TASK_ROUTE_REUSE_PUBLISHED,
)


def _blueprint(
    blueprint_id: str,
    *,
    build_strategy: str,
    route_keywords: list[str],
    required_inputs: list[str],
    required_capabilities: list[str],
) -> CapabilityBlueprint:
    return CapabilityBlueprint(
        blueprint_id=blueprint_id,
        title=blueprint_id,
        summary=blueprint_id,
        scenario=blueprint_id,
        build_strategy=build_strategy,
        route_keywords=route_keywords,
        required_inputs=required_inputs,
        required_capabilities=required_capabilities,
    )


def test_router_selects_knowledge_blueprint_when_sample_path_is_available() -> None:
    router = TaskRouterService()
    blueprints = [
        _blueprint(
            "minimal",
            build_strategy="minimal",
            route_keywords=["简单"],
            required_inputs=[],
            required_capabilities=["llm"],
        ),
        _blueprint(
            "knowledge-native",
            build_strategy="knowledge-native",
            route_keywords=["知识库", "项目代号"],
            required_inputs=["knowledge_source"],
            required_capabilities=["knowledge-base"],
        ),
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="请用知识库回答项目代号是什么",
            app_name="test",
            sample_path="sample.txt",
        ),
        blueprints=blueprints,
        workflow_artifacts=[],
        exploration_memory=ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            datasets=[],
            block_types=["knowledge-retrieval"],
        ),
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "knowledge-native"


def test_router_prefers_reusable_published_workflow_when_it_matches_task() -> None:
    router = TaskRouterService()
    artifacts = [
        WorkflowArtifactRecord(
            record_id="knowledge-artifact",
            blueprint_id="knowledge-native",
            scenario="knowledge-native",
            app_id="app-1",
            app_name="Knowledge Workflow",
            mode="workflow",
            validation_query="query",
            capabilities=["knowledge-base"],
            route_keywords=["知识库", "项目代号"],
            published=True,
        )
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="请直接复用知识库工作流回答项目代号",
            app_name="test",
            sample_path="sample.txt",
        ),
        blueprints=[
            _blueprint(
                "knowledge-native",
                build_strategy="knowledge-native",
                route_keywords=["知识库"],
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base"],
            )
        ],
        workflow_artifacts=artifacts,
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_REUSE_PUBLISHED
    assert route.artifact_record_id == "knowledge-artifact"


def test_router_respects_requested_knowledge_workflow_mode() -> None:
    router = TaskRouterService()
    blueprints = [
        _blueprint(
            "knowledge-native",
            build_strategy="knowledge-native",
            route_keywords=["知识库"],
            required_inputs=["knowledge_source"],
            required_capabilities=["knowledge-base"],
        ),
        _blueprint(
            "knowledge-api",
            build_strategy="knowledge-api",
            route_keywords=["知识库"],
            required_inputs=["knowledge_source"],
            required_capabilities=["knowledge-base"],
        ),
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="请用知识库回答项目代号",
            app_name="test",
            sample_path="sample.txt",
            workflow_mode="api-retrieval",
        ),
        blueprints=blueprints,
        workflow_artifacts=[],
        exploration_memory=ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            datasets=[],
            block_types=["knowledge-retrieval"],
        ),
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "knowledge-api"


def test_router_uses_requested_model_profile() -> None:
    router = TaskRouterService()
    blueprints = [
        _blueprint(
            "minimal",
            build_strategy="minimal",
            route_keywords=["问好"],
            required_inputs=[],
            required_capabilities=["llm"],
        ),
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="请简单问好",
            app_name="test",
            model_profile=MODEL_PROFILE_BALANCED_TEXT,
        ),
        blueprints=blueprints,
        workflow_artifacts=[],
        exploration_memory=None,
    )

    assert route.recommended_model_profile == MODEL_PROFILE_BALANCED_TEXT


def test_router_prefers_more_recent_reusable_artifact_when_scores_tie() -> None:
    router = TaskRouterService()
    artifacts = [
        WorkflowArtifactRecord(
            record_id="older",
            blueprint_id="knowledge-native",
            scenario="knowledge-native",
            app_id="app-1",
            app_name="Older Knowledge Workflow",
            mode="workflow",
            validation_query="query",
            capabilities=["knowledge-base"],
            route_keywords=["知识库", "项目代号"],
            published=True,
            created_at="2026-03-23T10:00:00+00:00",
        ),
        WorkflowArtifactRecord(
            record_id="newer",
            blueprint_id="knowledge-native",
            scenario="knowledge-native",
            app_id="app-2",
            app_name="Newer Knowledge Workflow",
            mode="workflow",
            validation_query="query",
            capabilities=["knowledge-base"],
            route_keywords=["知识库", "项目代号"],
            published=True,
            created_at="2026-03-23T11:00:00+00:00",
        ),
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="请复用知识库工作流回答项目代号",
            app_name="test",
        ),
        blueprints=[],
        workflow_artifacts=artifacts,
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_REUSE_PUBLISHED
    assert route.artifact_record_id == "newer"
