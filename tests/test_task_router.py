from openclaw_dify_expert_agent.application.services.task_router import TaskRouterService
from openclaw_dify_expert_agent.domain.expert import (
    ExplorationStrategyPlan,
    MODEL_PROFILE_BALANCED_TEXT,
    CapabilityBlueprint,
    ExpertTaskRequest,
    ExplorationMemory,
    TASK_ROUTE_MISSING_INPUTS,
    WorkflowArtifactRecord,
    TASK_ROUTE_BUILD_BLUEPRINT,
    TASK_ROUTE_REUSE_PUBLISHED,
)
from openclaw_dify_expert_agent.domain.feasibility import TaskContractInference
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.domain.runtime_inputs import (
    RUNTIME_FILE_MODE_DATASET_BOUND,
    RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT,
    WorkflowInputContract,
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


class FakePlanner:
    def plan(self, **_: object):
        return (
            ProbeResult(name="openclaw.route_planner", status=ProbeStatus.OK, detail="ok"),
            ExplorationStrategyPlan(
                summary="优先走知识库问答蓝图。",
                preferred_blueprint_id="knowledge-api",
                preferred_build_strategy="knowledge-api",
                should_reuse_existing=False,
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "http-service"],
                intent_tags=["knowledge-qa"],
                strategy_hints=["evidence-first"],
                recommended_model_profile=MODEL_PROFILE_BALANCED_TEXT,
                confidence=0.88,
            ),
        )


class FakeComplexPlanner:
    def plan(self, **_: object):
        return (
            ProbeResult(name="openclaw.route_planner", status=ProbeStatus.OK, detail="ok"),
            ExplorationStrategyPlan(
                summary="错误地偏向复杂编排。",
                preferred_blueprint_id="complex-capability-zh",
                preferred_build_strategy="complex",
                should_reuse_existing=False,
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "http-service", "builtin-tool", "llm-review"],
                intent_tags=["knowledge-grounded"],
                strategy_hints=["overbuilt-plan"],
                recommended_model_profile=MODEL_PROFILE_BALANCED_TEXT,
                confidence=0.9,
            ),
        )


class FakeAdvancedMismatchPlanner:
    def plan(self, **_: object):
        return (
            ProbeResult(name="openclaw.route_planner", status=ProbeStatus.OK, detail="ok"),
            ExplorationStrategyPlan(
                summary="Prefer the smallest retrieval workflow even though iteration and loop are required.",
                preferred_blueprint_id="knowledge-api-zh",
                preferred_build_strategy="knowledge-api",
                should_reuse_existing=False,
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "iteration", "loop"],
                intent_tags=["knowledge-grounded", "advanced-suite"],
                strategy_hints=["iteration-and-loop-required"],
                recommended_model_profile=MODEL_PROFILE_BALANCED_TEXT,
                confidence=0.83,
            ),
        )


class FakeCorruptedEncodingPlanner:
    def plan(self, **_: object):
        return (
            ProbeResult(name="openclaw.route_planner", status=ProbeStatus.OK, detail="ok"),
            ExplorationStrategyPlan(
                summary="严重错误：任务文本和验证查询出现字符编码损坏，字段显示为全问号字符。",
                preferred_blueprint_id="knowledge-native-zh",
                preferred_build_strategy="knowledge-native",
                should_reuse_existing=False,
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base"],
                intent_tags=["encoding-corrupted"],
                strategy_hints=["全问号字符", "不推荐执行任何工作流"],
                recommended_model_profile=MODEL_PROFILE_BALANCED_TEXT,
                confidence=0.91,
            ),
        )


class FakeContractAnalyzer:
    def infer(self, **_: object):
        return (
            ProbeResult(name="openclaw.task_contract", status=ProbeStatus.OK, detail="ok"),
            TaskContractInference(
                summary="The task requires real tool execution rather than a direct text answer.",
                objective_type="actuation",
                risk_level="high",
                requires_tooling=True,
                requires_side_effect_execution=True,
                pure_llm_path_allowed=False,
                small_model_direct_answer_allowed=False,
                recommended_build_strategies=["tool"],
                forbidden_build_strategies=["minimal"],
                confidence=0.94,
            ),
        )


class FakeDocumentContractAnalyzer:
    def infer(self, **_: object):
        return (
            ProbeResult(name="openclaw.task_contract", status=ProbeStatus.OK, detail="ok"),
            TaskContractInference(
                summary="The task requires grounded, verified, structured document analysis.",
                objective_type="document_analysis_with_structured_output",
                risk_level="low",
                workload_scale="small",
                requires_grounding=True,
                requires_verification=True,
                requires_structured_output=True,
                pure_llm_path_allowed=True,
                small_model_direct_answer_allowed=True,
                confidence=0.93,
            ),
        )


class FakeAdvancedNodeContractAnalyzer:
    def infer(self, **_: object):
        return (
            ProbeResult(name="openclaw.task_contract", status=ProbeStatus.OK, detail="ok"),
            TaskContractInference(
                summary=(
                    "The task needs grounded knowledge retrieval and explicit iteration/loop nodes, "
                    "but does not require standalone HTTP or tool steps."
                ),
                objective_type="grounded_analysis",
                risk_level="medium",
                requires_retrieval=True,
                requires_iteration=True,
                requires_external_service=True,
                requires_tooling=True,
                requires_grounding=True,
                pure_llm_path_allowed=False,
                small_model_direct_answer_allowed=False,
                recommended_build_strategies=["advanced-suite", "knowledge-api"],
                confidence=0.91,
            ),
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
    assert route.blueprint_id == "knowledge-native"
    assert route.artifact_record_id == "knowledge-artifact"


def test_router_does_not_reuse_dataset_bound_artifact_for_new_uploaded_document() -> None:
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
            route_keywords=["知识库"],
            published=True,
            bound_dataset_ids=["dataset-1"],
            input_contract=WorkflowInputContract(
                accepted_inputs=["query"],
                runtime_file_mode=RUNTIME_FILE_MODE_DATASET_BOUND,
                reusable_with_new_file_inputs=False,
            ),
        )
    ]
    blueprints = [
        _blueprint(
            "long-text-analysis-zh",
            build_strategy="long-text-analysis",
            route_keywords=["长文本", "文档分析"],
            required_inputs=["document_source"],
            required_capabilities=["iteration", "llm"],
        )
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="请分析这份上传文档的风险。",
            app_name="test",
            document_text="这里是一份新的上传文档内容。",
        ),
        blueprints=blueprints,
        workflow_artifacts=artifacts,
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "long-text-analysis-zh"


def test_router_reuses_document_text_artifact_after_file_normalization() -> None:
    router = TaskRouterService()
    artifacts = [
        WorkflowArtifactRecord(
            record_id="long-text-artifact",
            blueprint_id="long-text-analysis-zh",
            scenario="long-text-analysis",
            app_id="app-2",
            app_name="Long Text Workflow",
            mode="workflow",
            validation_query="query",
            capabilities=["iteration", "llm"],
            route_keywords=["长文本", "文档分析"],
            published=True,
            input_contract=WorkflowInputContract(
                accepted_inputs=["document_text", "analysis_goal"],
                runtime_file_mode=RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT,
                reusable_with_new_file_inputs=True,
            ),
        )
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="请复用已有能力总结这份长文档。",
            app_name="test",
            document_text="这是归一化后的长文内容。",
        ),
        blueprints=[
            _blueprint(
                "long-text-analysis-zh",
                build_strategy="long-text-analysis",
                route_keywords=["长文本", "文档分析"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            )
        ],
        workflow_artifacts=artifacts,
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_REUSE_PUBLISHED
    assert route.blueprint_id == "long-text-analysis-zh"
    assert route.artifact_record_id == "long-text-artifact"


def test_router_reuses_dataset_bound_knowledge_artifact_for_new_uploaded_sample() -> None:
    router = TaskRouterService()
    artifacts = [
        WorkflowArtifactRecord(
            record_id="knowledge-template",
            blueprint_id="knowledge-api-zh",
            scenario="knowledge-api",
            app_id="app-3",
            app_name="Knowledge Template",
            mode="workflow",
            validation_query="query",
            capabilities=["knowledge-base", "http-service"],
            route_keywords=["knowledge", "dataset"],
            published=True,
            bound_dataset_ids=["dataset-1"],
            input_contract=WorkflowInputContract(
                accepted_inputs=["query"],
                runtime_file_mode=RUNTIME_FILE_MODE_DATASET_BOUND,
                reusable_with_new_file_inputs=False,
            ),
        )
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="Reuse the existing knowledge workflow for this uploaded knowledge sample.",
            app_name="test",
            sample_path="sample.txt",
            workflow_mode="api-retrieval",
        ),
        blueprints=[
            _blueprint(
                "knowledge-api-zh",
                build_strategy="knowledge-api",
                route_keywords=["knowledge", "dataset"],
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "http-service"],
            )
        ],
        workflow_artifacts=artifacts,
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_REUSE_PUBLISHED
    assert route.blueprint_id == "knowledge-api-zh"
    assert route.artifact_record_id == "knowledge-template"


def test_router_reuses_long_text_artifact_when_contract_requires_verification() -> None:
    router = TaskRouterService(task_contract_analyzer=FakeDocumentContractAnalyzer())
    artifacts = [
        WorkflowArtifactRecord(
            record_id="long-text-artifact",
            blueprint_id="long-text-analysis-zh",
            scenario="long-text-analysis",
            app_id="app-2",
            app_name="Long Text Workflow",
            mode="workflow",
            validation_query="query",
            capabilities=["iteration", "llm"],
            route_keywords=["long text", "document analysis"],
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
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="Analyze the uploaded document and return key findings, risks, and next actions.",
            app_name="test",
            validation_query="Summarize the document's key findings, risks, and next actions.",
            document_text="This is a normalized short document used to verify contract-aware workflow reuse.",
        ),
        blueprints=[
            _blueprint(
                "long-text-analysis-zh",
                build_strategy="long-text-analysis",
                route_keywords=["long text", "document analysis"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            )
        ],
        workflow_artifacts=artifacts,
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_REUSE_PUBLISHED
    assert route.artifact_record_id == "long-text-artifact"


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


def test_router_prefers_openclaw_plan_over_keyword_heuristics() -> None:
    router = TaskRouterService(planner=FakePlanner())
    blueprints = [
        _blueprint(
            "minimal",
            build_strategy="minimal",
            route_keywords=["简单"],
            required_inputs=[],
            required_capabilities=["llm"],
        ),
        _blueprint(
            "knowledge-api",
            build_strategy="knowledge-api",
            route_keywords=["知识库"],
            required_inputs=["knowledge_source"],
            required_capabilities=["knowledge-base", "http-service"],
        ),
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="请处理这个企业问答任务",
            app_name="test",
            sample_path="sample.txt",
        ),
        blueprints=blueprints,
        workflow_artifacts=[],
        exploration_memory=ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            datasets=[],
            block_types=["knowledge-retrieval", "http-request"],
        ),
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "knowledge-api"
    assert route.recommended_model_profile == MODEL_PROFILE_BALANCED_TEXT
    assert route.planning_source == "openclaw"
    assert route.planning_summary == "优先走知识库问答蓝图。"
    assert route.intent_tags == ["knowledge-qa"]
    assert route.strategy_hints == ["evidence-first"]


def test_router_rejects_overbuilt_complex_plan_for_simple_knowledge_task() -> None:
    router = TaskRouterService(planner=FakeComplexPlanner())
    blueprints = [
        _blueprint(
            "knowledge-native-zh",
            build_strategy="knowledge-native",
            route_keywords=["知识库", "项目代号"],
            required_inputs=["knowledge_source"],
            required_capabilities=["knowledge-base"],
        ),
        _blueprint(
            "complex-capability-zh",
            build_strategy="complex",
            route_keywords=["知识库", "HTTP", "时间"],
            required_inputs=["knowledge_source"],
            required_capabilities=["knowledge-base", "http-service", "builtin-tool", "llm-review"],
        ),
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="请基于知识库用简体中文回答项目代号。",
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
    assert route.blueprint_id == "knowledge-native-zh"
    assert route.planning_source == "openclaw"


def test_router_falls_back_when_openclaw_claims_valid_input_is_corrupted() -> None:
    router = TaskRouterService(planner=FakeCorruptedEncodingPlanner())
    blueprints = [
        _blueprint(
            "knowledge-native-zh",
            build_strategy="knowledge-native",
            route_keywords=["知识库"],
            required_inputs=["knowledge_source"],
            required_capabilities=["knowledge-base"],
        ),
        _blueprint(
            "complex-capability-zh",
            build_strategy="complex",
            route_keywords=["知识库", "HTTP", "时间", "探针"],
            required_inputs=["knowledge_source"],
            required_capabilities=["knowledge-base", "http-service", "builtin-tool", "llm-review"],
        ),
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="请构建复杂工作流，结合知识库、HTTP 探针和当前时间，判断是否允许开放内部试用窗口，并输出结论、证据、运行检查和风险与下一步。",
            app_name="test",
            sample_path="sample.txt",
        ),
        blueprints=blueprints,
        workflow_artifacts=[],
        exploration_memory=ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            datasets=[],
            block_types=["knowledge-retrieval", "http-request", "tool"],
        ),
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "complex-capability-zh"
    assert route.planning_source == "hybrid"
    assert any("corrupted task text" in item for item in route.feasibility_warnings)


def test_router_uses_openclaw_contract_to_block_minimal_route() -> None:
    router = TaskRouterService(task_contract_analyzer=FakeContractAnalyzer())
    blueprints = [
        _blueprint(
            "minimal",
            build_strategy="minimal",
            route_keywords=["chat"],
            required_inputs=[],
            required_capabilities=["llm"],
        ),
        _blueprint(
            "tool",
            build_strategy="tool",
            route_keywords=["tool"],
            required_inputs=["tool_definition"],
            required_capabilities=["tool"],
        ),
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task="Handle the enterprise operation for this request.",
            app_name="test",
        ),
        blueprints=blueprints,
        workflow_artifacts=[],
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_MISSING_INPUTS
    assert route.blueprint_id == "tool"
    assert route.feasibility_profile is not None
    assert route.feasibility_profile.requires_tooling is True
    assert route.feasibility_profile.requires_side_effect_execution is True
    assert route.feasibility_profile.pure_llm_path_allowed is False


def test_router_overrides_planner_when_iteration_nodes_are_hard_required() -> None:
    router = TaskRouterService(planner=FakeAdvancedMismatchPlanner())
    route = router.route(
        request=ExpertTaskRequest(
            task="Build a workflow that includes knowledge retrieval, iteration, and loop nodes.",
            app_name="test",
            validation_query="Explain what the iteration and loop nodes output.",
            sample_path="sample.txt",
        ),
        blueprints=[
            _blueprint(
                "knowledge-api-zh",
                build_strategy="knowledge-api",
                route_keywords=["knowledge", "dataset"],
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "http-service"],
            ),
            _blueprint(
                "advanced-node-suite-zh",
                build_strategy="advanced-suite",
                route_keywords=["iteration", "loop"],
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "iteration", "loop"],
            ),
        ],
        workflow_artifacts=[],
        exploration_memory=ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            datasets=[{"id": "dataset-1"}],
            block_types=["knowledge-retrieval", "iteration", "loop"],
        ),
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "advanced-node-suite-zh"


def test_router_overrides_planner_when_explicit_advanced_nodes_request_is_overconstrained() -> None:
    router = TaskRouterService(
        planner=FakeAdvancedMismatchPlanner(),
        task_contract_analyzer=FakeAdvancedNodeContractAnalyzer(),
    )
    route = router.route(
        request=ExpertTaskRequest(
            task="请构建一个包含知识库、迭代和循环等高级节点的工作流，并说明这些节点会输出什么。",
            app_name="test",
            validation_query="请说明项目代号，以及迭代和循环节点会输出什么。",
            sample_path="sample.txt",
        ),
        blueprints=[
            _blueprint(
                "knowledge-api-zh",
                build_strategy="knowledge-api",
                route_keywords=["knowledge", "dataset"],
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "http-service"],
            ),
            _blueprint(
                "advanced-node-suite-zh",
                build_strategy="advanced-suite",
                route_keywords=["iteration", "loop"],
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "iteration", "loop"],
            ),
        ],
        workflow_artifacts=[],
        exploration_memory=ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            datasets=[{"id": "dataset-1"}],
            block_types=["knowledge-retrieval", "iteration", "loop"],
        ),
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "advanced-node-suite-zh"
