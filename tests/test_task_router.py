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
    FILE_KIND_CODE,
    RUNTIME_FILE_MODE_DATASET_BOUND,
    RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT,
    RuntimeFileReference,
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


class FakeDocumentRetrievalContractAnalyzer:
    def infer(self, **_: object):
        return (
            ProbeResult(name="openclaw.task_contract", status=ProbeStatus.OK, detail="ok"),
            TaskContractInference(
                summary="The task is document-grounded, but the planner incorrectly insists on retrieval.",
                objective_type="grounded_analysis",
                risk_level="medium",
                requires_retrieval=True,
                requires_grounding=True,
                requires_structured_output=True,
                pure_llm_path_allowed=False,
                small_model_direct_answer_allowed=False,
                confidence=0.95,
            ),
        )


class FakeMisclassifiedDocumentPlanner:
    def plan(self, **_: object):
        return (
            ProbeResult(name="openclaw.route_planner", status=ProbeStatus.OK, detail="ok"),
            ExplorationStrategyPlan(
                summary="优先复用 knowledge-native-zh 工作流处理这份文档。",
                preferred_blueprint_id="knowledge-native-zh",
                preferred_build_strategy="knowledge-native",
                should_reuse_existing=True,
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base"],
                intent_tags=["migration-plan", "evidence-trace"],
                strategy_hints=["复用 knowledge-native-zh 工作流", "需要知识库检索"],
                recommended_model_profile=MODEL_PROFILE_BALANCED_TEXT,
                confidence=0.87,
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


def test_router_prefers_document_grounded_plan_for_attached_migration_plan_documents() -> None:
    router = TaskRouterService(planner=FakeComplexPlanner())
    route = router.route(
        request=ExpertTaskRequest(
            task=(
                "请基于附带文档为实施工程师生成迁移到另一台电脑的上线执行方案，"
                "按前置检查、迁移步骤、风险与回滚、人工确认事项输出。"
            ),
            app_name="test",
            validation_query=(
                "请只基于 README.zh-CN.md 和 MIGRATION.md 输出迁移方案，"
                "并在步骤后标注 Dify、OpenClaw gateway 或两者。"
            ),
            document_text=(
                "README.zh-CN.md 说明了 ocde health --json、ocde run-expert-task 和 OpenClaw gateway 的接入方式。"
                "docs/MIGRATION.md 说明了 Docker Desktop、Dify 容器、BASE_URL、CONSOLE_API_URL、"
                "OpenClaw gateway 端口 18789 以及迁移时需要核对的服务连接。"
            ),
            runtime_files=[
                RuntimeFileReference(path="README.zh-CN.md"),
                RuntimeFileReference(path="docs/MIGRATION.md"),
            ],
        ),
        blueprints=[
            _blueprint(
                "document-grounded-plan-zh",
                build_strategy="document-grounded-plan",
                route_keywords=["handover", "runbook", "migration plan"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "long-text-analysis-zh",
                build_strategy="long-text-analysis",
                route_keywords=["长文本", "文档分析", "迁移方案"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "complex-capability-zh",
                build_strategy="complex",
                route_keywords=["知识库", "HTTP", "时间"],
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "http-service", "builtin-tool", "llm-review"],
            ),
        ],
        workflow_artifacts=[],
        exploration_memory=ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            datasets=[],
            block_types=["http-request", "llm"],
        ),
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "document-grounded-plan-zh"
    assert route.planning_source == "hybrid"


def test_router_normalizes_misclassified_openclaw_plan_for_pure_document_source_tasks() -> None:
    router = TaskRouterService(planner=FakeMisclassifiedDocumentPlanner())

    route = router.route(
        request=ExpertTaskRequest(
            task=(
                "请基于附件文档，为项目接手人与实施工程师输出一份可直接执行的交接与日志驱动轮询方案。"
                "必须严格按项目边界与职责、最小状态契约、Dify 工作流设计、轮询退出规则、后端改造清单、风险与边界输出。"
            ),
            app_name="test",
            document_text="文档说明了 intake/runs、runs/{run_id}、updated_at、event_cursor 等接口与轮询字段。",
            runtime_files=[RuntimeFileReference(path=r"F:\tmp\项目交接与日志驱动轮询方案.md")],
        ),
        blueprints=[
            _blueprint(
                "document-grounded-plan-zh",
                build_strategy="document-grounded-plan",
                route_keywords=["handover", "integration plan", "runbook"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "long-text-analysis-zh",
                build_strategy="long-text-analysis",
                route_keywords=["长文本", "文档分析"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "knowledge-native-zh",
                build_strategy="knowledge-native",
                route_keywords=["知识库", "检索"],
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base"],
            ),
        ],
        workflow_artifacts=[],
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "document-grounded-plan-zh"
    assert route.planning_source == "hybrid"
    assert "document_source" in route.planning_summary
    assert route.strategy_hints
    assert any("document_source" in item for item in route.strategy_hints)
    assert all("knowledge-native" not in item for item in route.strategy_hints)


def test_router_ignores_negated_knowledge_request_markers() -> None:
    text = (
        "\u8bf7\u4e25\u683c\u57fa\u4e8e\u9644\u4ef6\u6587\u6863\u8f93\u51fa\u4ea4\u63a5\u65b9\u6848\uff0c"
        "\u4e0d\u8981\u628a\u4e0a\u4f20\u6587\u6863\u5f53\u6210\u77e5\u8bc6\u5e93\u68c0\u7d22\u4efb\u52a1\u3002"
    ).lower()

    assert TaskRouterService._mentions_knowledge_source_request(text) is False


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
                "document-grounded-plan-zh",
                build_strategy="document-grounded-plan",
                route_keywords=["handover", "integration plan", "runbook"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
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


def test_router_does_not_reuse_generic_long_text_artifact_for_explicit_migration_contract() -> None:
    router = TaskRouterService(planner=FakeComplexPlanner())
    artifacts = [
        WorkflowArtifactRecord(
            record_id="generic-long-text",
            blueprint_id="long-text-analysis-zh",
            scenario="long-text-analysis",
            app_id="app-9",
            app_name="Generic Long Text Workflow",
            mode="workflow",
            validation_query="请输出执行摘要、关键结论、主要风险、后续动作和证据与范围。",
            capabilities=["iteration", "llm"],
            route_keywords=["长文本", "文档分析"],
            published=True,
            planning_summary="通用长文本摘要工作流。",
            strategy_hints=["management-summary"],
            input_contract=WorkflowInputContract(
                accepted_inputs=["document_text", "analysis_goal"],
                runtime_file_mode=RUNTIME_FILE_MODE_NORMALIZE_TO_TEXT,
                reusable_with_new_file_inputs=True,
            ),
        )
    ]

    route = router.route(
        request=ExpertTaskRequest(
            task=(
                "请基于附带文档输出迁移到另一台电脑的上线执行方案，"
                "按前置检查、迁移步骤、风险与回滚、人工确认事项四段展开。"
            ),
            app_name="test",
            validation_query=(
                "请只基于 README.zh-CN.md 和 docs/MIGRATION.md 输出迁移方案，"
                "并在对应步骤后标注依赖：Dify、OpenClaw gateway 或两者。"
            ),
            document_text="README.zh-CN.md 和 docs/MIGRATION.md 介绍了迁移、服务连接和环境变量。",
            runtime_files=[
                RuntimeFileReference(path="README.zh-CN.md"),
                RuntimeFileReference(path="docs/MIGRATION.md"),
            ],
        ),
        blueprints=[
            _blueprint(
                "document-grounded-plan-zh",
                build_strategy="document-grounded-plan",
                route_keywords=["handover", "runbook", "migration plan"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "long-text-analysis-zh",
                build_strategy="long-text-analysis",
                route_keywords=["长文本", "文档分析", "迁移方案"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "complex-capability-zh",
                build_strategy="complex",
                route_keywords=["知识库", "HTTP", "时间"],
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "http-service", "builtin-tool", "llm-review"],
            ),
        ],
        workflow_artifacts=artifacts,
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "document-grounded-plan-zh"


def test_router_reuses_document_grounded_plan_artifact_for_handover_tasks() -> None:
    router = TaskRouterService()
    artifacts = [
        WorkflowArtifactRecord(
            record_id="document-plan-artifact",
            blueprint_id="document-grounded-plan-zh",
            scenario="document-grounded-plan",
            app_id="app-10",
            app_name="Document Grounded Plan",
            mode="workflow",
            validation_query="query",
            capabilities=["iteration", "llm"],
            route_keywords=["handover", "integration plan", "runbook"],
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
            task=(
                "璇峰熀浜庨檮浠舵枃妗ｏ紝涓洪」鐩帴鎵嬩汉杈撳嚭涓€浠藉彲鐩存帴鎵ц鐨?Dify 闆嗘垚鏂规銆?"
                "蹇呴』鎸夐」鐩竟鐣屼笌鑱岃矗銆佹渶灏忕姸鎬佸绾︺€丏ify 宸ヤ綔娴佽璁°€佽疆璇㈤€€鍑鸿鍒欍€佸悗绔敼閫犳竻鍗曘€侀闄╀笌杈圭晫杈撳嚭銆?"
            ),
            app_name="test",
            document_text=(
                "鏂囨。瀹氫箟浜?POST /api/v1/agent/intake/runs銆丟ET /api/v1/agent/runs/{run_id}銆?"
                "status銆乻tage銆乽pdated_at銆乸rogress銆乪vent_cursor銆乶ext_poll_after_s銆乧ontinue_wait銆?"
            ),
            runtime_files=[RuntimeFileReference(path=r"F:\tmp\椤圭洰浜ゆ帴涓庢棩蹇楅┍鍔ㄨ疆璇㈡柟妗?md")],
        ),
        blueprints=[
            _blueprint(
                "document-grounded-plan-zh",
                build_strategy="document-grounded-plan",
                route_keywords=["handover", "integration plan", "runbook"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "long-text-analysis-zh",
                build_strategy="long-text-analysis",
                route_keywords=["long text", "document analysis"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
        ],
        workflow_artifacts=artifacts,
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_REUSE_PUBLISHED
    assert route.blueprint_id == "document-grounded-plan-zh"
    assert route.artifact_record_id == "document-plan-artifact"


def test_router_prefers_document_grounded_plan_for_document_handover_integration_plan() -> None:
    router = TaskRouterService()

    route = router.route(
        request=ExpertTaskRequest(
            task=(
                "请基于附件文档，为项目接手人输出一份可直接执行的 Dify 集成方案。"
                "必须严格按 项目边界与职责、最小状态契约、Dify 工作流设计、轮询退出规则、"
                "后端改造清单、风险与边界 六段输出；不得引入文档未提及的新接口。"
            ),
            app_name="test",
            document_text=(
                "文档说明了 intake/runs、runs/{run_id}、result、artifacts 接口，"
                "以及 status、stage、updated_at、progress、event_cursor 的轮询判断方式。"
            ),
            runtime_files=[RuntimeFileReference(path=r"F:\tmp\项目交接与日志驱动轮询方案.md")],
        ),
        blueprints=[
            _blueprint(
                "document-grounded-plan-zh",
                build_strategy="document-grounded-plan",
                route_keywords=["handover", "integration plan", "runbook"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "long-text-analysis-zh",
                build_strategy="long-text-analysis",
                route_keywords=["长文本", "文档分析", "集成方案"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "http-service-probe",
                build_strategy="http-service",
                route_keywords=["http", "api", "接口", "服务"],
                required_inputs=["service_url_template"],
                required_capabilities=["http-service", "llm"],
            ),
        ],
        workflow_artifacts=[],
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "document-grounded-plan-zh"


def test_router_relaxes_retrieval_for_pure_document_source_handover_tasks() -> None:
    router = TaskRouterService(
        planner=FakePlanner(),
        task_contract_analyzer=FakeDocumentRetrievalContractAnalyzer(),
    )

    route = router.route(
        request=ExpertTaskRequest(
            task=(
                "请基于附件文档，为项目接手人输出一份可直接执行的 Dify 集成方案。"
                "必须按项目边界与职责、最小状态契约、Dify 工作流设计、轮询退出规则、后端改造清单、风险与边界输出。"
            ),
            app_name="test",
            document_text=(
                "文档定义了 POST /api/v1/agent/intake/runs、GET /api/v1/agent/runs/{run_id}、"
                "status、stage、updated_at、progress、event_cursor、next_poll_after_s、continue_wait、"
                "terminal、terminal_reason 等接口与状态字段。"
            ),
            runtime_files=[RuntimeFileReference(path=r"F:\tmp\项目交接与日志驱动轮询方案.md")],
        ),
        blueprints=[
            _blueprint(
                "long-text-analysis-zh",
                build_strategy="long-text-analysis",
                route_keywords=["长文本", "文档分析", "集成方案"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "knowledge-api-zh",
                build_strategy="knowledge-api",
                route_keywords=["知识库", "检索"],
                required_inputs=["knowledge_source"],
                required_capabilities=["knowledge-base", "http-service"],
            ),
        ],
        workflow_artifacts=[],
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "long-text-analysis-zh"
    assert route.feasibility_profile is not None
    assert route.feasibility_profile.requires_retrieval is False


def test_router_prefers_document_analysis_blueprint_when_http_is_only_a_supporting_check() -> None:
    router = TaskRouterService()

    route = router.route(
        request=ExpertTaskRequest(
            task="请基于附件代码做缺陷分析、给出修复方案和回归策略，并同时检查网关连通性。",
            app_name="test",
            validation_query="请输出问题定位、修复方案、验证结论和风险边界。",
            document_text="def poll():\n    if status == 'done': return result\n    return None\n",
            runtime_files=[RuntimeFileReference(path="executor.py", file_kind=FILE_KIND_CODE)],
            service_url_template="http://127.0.0.1:18789/",
        ),
        blueprints=[
            _blueprint(
                "long-text-analysis-zh",
                build_strategy="long-text-analysis",
                route_keywords=["code", "analysis", "review"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "http-service-probe",
                build_strategy="http-service",
                route_keywords=["http", "api", "probe"],
                required_inputs=["service_url_template"],
                required_capabilities=["http-service", "llm"],
            ),
        ],
        workflow_artifacts=[],
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "long-text-analysis-zh"


def test_router_prefers_document_analysis_blueprint_for_code_like_document_text_with_http_check() -> None:
    router = TaskRouterService()

    route = router.route(
        request=ExpertTaskRequest(
            task="请分析这段真实代码为何会触发 chunk_texts 上限，并同时检查网关连通性。",
            app_name="test",
            validation_query="请输出问题定位、修复方案和回归策略。",
            document_text=(
                "def _long_text_chunking_code(chunk_size_chars, overlap_chars):\n"
                "    MAX_CHUNKS = 28\n"
                "    def _rebalance_chunks(chunks):\n"
                "        return chunks\n"
                "    return {\n"
                "        'chunk_texts': chunks,\n"
                "        'document_profile': profile,\n"
                "    }\n"
            )
            * 25,
            service_url_template="http://127.0.0.1:18789/",
        ),
        blueprints=[
            _blueprint(
                "long-text-analysis-zh",
                build_strategy="long-text-analysis",
                route_keywords=["code", "analysis", "review"],
                required_inputs=["document_source"],
                required_capabilities=["iteration", "llm"],
            ),
            _blueprint(
                "http-service-probe",
                build_strategy="http-service",
                route_keywords=["http", "api", "probe"],
                required_inputs=["service_url_template"],
                required_capabilities=["http-service", "llm"],
            ),
        ],
        workflow_artifacts=[],
        exploration_memory=None,
    )

    assert route.action == TASK_ROUTE_BUILD_BLUEPRINT
    assert route.blueprint_id == "long-text-analysis-zh"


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
