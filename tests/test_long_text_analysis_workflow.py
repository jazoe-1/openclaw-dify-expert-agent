from openclaw_dify_expert_agent.application.services.long_text_analysis_workflow import (
    DEFAULT_LONG_TEXT_RESPONSE_SECTIONS,
    MIGRATION_PLAN_RESPONSE_SECTIONS,
    LongTextAnalysisWorkflowService,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
    _long_text_chunking_code,
    build_long_text_analysis_workflow_graph,
)


class FakeDifyClient:
    def __init__(self) -> None:
        self.synced_graph: dict[str, object] | None = None
        self.run_inputs: dict[str, object] | None = None

    def login(self) -> ProbeResult:
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")

    def get_ranked_llm_models(self) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="models", status=ProbeStatus.OK, detail="ok"),
            [{"provider": "provider-a", "model": "model-a", "mode": "chat", "context_size": 32000}],
        )

    def create_app(self, *, name: str, mode: str, description: str = "") -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="create", status=ProbeStatus.OK, detail="ok"),
            {"id": "app-1", "name": name, "mode": mode},
        )

    def get_draft_workflow(self, app_id: str) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="draft", status=ProbeStatus.OK, detail="ok"),
            {"hash": "draft-hash-1"},
        )

    def sync_draft_workflow(
        self,
        *,
        app_id: str,
        graph: dict[str, object],
        features: dict[str, object],
        environment_variables: list[dict[str, object]] | None = None,
        conversation_variables: list[dict[str, object]] | None = None,
        draft_hash: str | None = None,
    ) -> tuple[ProbeResult, dict[str, str] | None]:
        self.synced_graph = graph
        return (
            ProbeResult(name="sync", status=ProbeStatus.OK, detail="ok"),
            {"hash": "draft-hash-2"},
        )

    def run_draft_workflow(
        self,
        *,
        app_id: str,
        inputs: dict[str, object],
        files: list[dict[str, object]] | None = None,
    ) -> tuple[ProbeResult, list[dict[str, object]]]:
        self.run_inputs = inputs
        return (
            ProbeResult(name="run", status=ProbeStatus.OK, detail="ok"),
            [
                {
                    "event": "workflow_finished",
                    "workflow_run_id": "run-1",
                    "task_id": "task-1",
                    "data": {"status": "succeeded", "outputs": {"text": "ok"}},
                }
            ],
        )

    def publish_workflow(
        self,
        *,
        app_id: str,
        marked_name: str = "",
        marked_comment: str = "",
    ) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="publish", status=ProbeStatus.OK, detail="ok"),
            {"created_at": "now"},
        )


def test_long_text_analysis_graph_contains_bounded_reduction_stages() -> None:
    graph = build_long_text_analysis_workflow_graph(
        model_provider="provider-a",
        model_name="model-a",
    )

    node_types = {
        node.get("data", {}).get("type")
        for node in graph["nodes"]
        if isinstance(node, dict)
    }
    assert {"start", "code", "iteration", "iteration-start", "llm", "end"} <= node_types

    start_node = next(node for node in graph["nodes"] if node.get("id") == "start")
    chunk_iteration = next(node for node in graph["nodes"] if node.get("id") == "iteration_chunk_1")
    batch_iteration = next(node for node in graph["nodes"] if node.get("id") == "iteration_batch_1")
    review_node = next(node for node in graph["nodes"] if node.get("id") == "llm_review_1")
    end_node = next(node for node in graph["nodes"] if node.get("id") == "end_1")

    start_vars = {item["variable"]: item for item in start_node["data"]["variables"]}
    assert {"document_text", "analysis_goal"} <= set(start_vars)
    assert start_vars["document_text"]["max_length"] >= 300000
    assert chunk_iteration["data"]["output_selector"] == ["llm_chunk_1", "text"]
    assert batch_iteration["data"]["output_selector"] == ["llm_batch_1", "text"]
    assert review_node["data"]["type"] == "llm"
    assert any(item["variable"] == "structured_output" for item in end_node["data"]["outputs"])


def test_long_text_chunking_code_caps_chunk_count_below_dify_iteration_limit() -> None:
    namespace: dict[str, object] = {}
    exec(_long_text_chunking_code(chunk_size_chars=2200, overlap_chars=180), namespace)
    main = namespace["main"]

    document_text = "\n\n".join(
        f"Section {index} " + ("A" * 4000)
        for index in range(1, 46)
    )
    result = main(document_text, "Inspect the executor implementation.")

    chunk_texts = result["chunk_texts"]
    profile = result["document_profile"]

    assert len(chunk_texts) <= 28
    assert profile["chunk_count"] <= 28
    assert profile["original_chunk_count"] >= profile["chunk_count"]
    assert profile["chunk_limit"] == 28


def test_long_text_analysis_workflow_builds_and_runs_with_validation_inputs() -> None:
    client = FakeDifyClient()
    service = LongTextAnalysisWorkflowService(client)

    result = service.build_and_validate(
        app_name="Long Text Workflow",
        validation_inputs={
            "document_text": "第一段。第二段。第三段。",
            "analysis_goal": "请输出风险和后续动作。",
        },
        publish=True,
    )

    assert result.run_status == "succeeded"
    assert result.published is True
    assert client.synced_graph is not None
    assert client.run_inputs == {
        "document_text": "第一段。第二段。第三段。",
        "analysis_goal": "请输出风险和后续动作。",
    }
    packager_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "code_packager_1")
    assert packager_node["data"]["type"] == "code"
    assert DEFAULT_LONG_TEXT_RESPONSE_SECTIONS


def test_long_text_analysis_workflow_infers_migration_sections_and_prompt_contract() -> None:
    client = FakeDifyClient()
    service = LongTextAnalysisWorkflowService(client)

    result = service.build_and_validate(
        app_name="Migration Plan Workflow",
        validation_inputs={
            "document_text": (
                "README.zh-CN.md 说明 ocde health --json 和 run-expert-task 的使用方式。"
                "docs/MIGRATION.md 说明 Docker Desktop、Dify 容器、OpenClaw gateway 端口 18789、"
                "BASE_URL 与 CONSOLE_API_URL 的配置要求。"
            ),
            "analysis_goal": (
                "请基于附带文档输出迁移到另一台电脑的上线执行方案，"
                "按前置检查、迁移步骤、风险与回滚、人工确认事项四段展开，"
                "并在步骤后标注 Dify、OpenClaw gateway 或两者。"
            ),
        },
        publish=False,
    )

    assert result.run_status == "succeeded"
    assert client.synced_graph is not None

    final_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "llm_final_1")
    review_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "llm_review_1")
    final_prompt = final_node["data"]["prompt_template"][0]["text"]
    review_prompt = review_node["data"]["prompt_template"][0]["text"]

    for section in MIGRATION_PLAN_RESPONSE_SECTIONS:
        assert section in final_prompt
        assert section in review_prompt
    assert "依据：" in final_prompt
    assert "反引号包裹的原文锚点" in final_prompt
    assert "中间层栏目名" in final_prompt
    assert "[依赖:Dify]" in final_prompt
    assert "[依赖:OpenClaw gateway]" in final_prompt
    assert "[依赖:两者]" in review_prompt
    assert "文档未提及" in review_prompt


def test_long_text_analysis_workflow_infers_custom_sections_from_analysis_goal() -> None:
    client = FakeDifyClient()
    service = LongTextAnalysisWorkflowService(client)

    result = service.build_and_validate(
        app_name="Handover Plan Workflow",
        validation_inputs={
            "document_text": (
                "文档说明了 intake/runs、runs/{run_id}、result、artifacts 接口，"
                "以及 status、stage、updated_at、progress、event_cursor 的轮询判断规则。"
            ),
            "analysis_goal": (
                "请基于附件文档输出接手方案，必须严格按 "
                "项目边界与职责、最小状态契约、Dify 工作流设计、轮询退出规则、后端改造清单、风险与边界 "
                "六段输出。"
            ),
        },
        publish=False,
    )

    assert result.run_status == "succeeded"
    assert client.synced_graph is not None

    final_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "llm_final_1")
    packager_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "code_packager_1")
    final_prompt = final_node["data"]["prompt_template"][0]["text"]
    packager_code = packager_node["data"]["code"]

    for section in [
        "项目边界与职责",
        "最小状态契约",
        "Dify 工作流设计",
        "轮询退出规则",
        "后端改造清单",
        "风险与边界",
    ]:
        assert section in final_prompt
        assert section in packager_code
    assert "批次结论" in final_prompt
    assert "GET /api/v1/agent/runs/{run_id}" in final_prompt


def test_long_text_analysis_workflow_strips_trailing_part_count_suffix_from_last_section() -> None:
    client = FakeDifyClient()
    service = LongTextAnalysisWorkflowService(client)

    result = service.build_and_validate(
        app_name="Handover Plan Workflow",
        validation_inputs={
            "document_text": (
                "文档说明了 intake/runs、runs/{run_id}、result、artifacts 接口，"
                "以及 status、stage、updated_at、progress、event_cursor 的轮询判断规则。"
            ),
            "analysis_goal": (
                "请严格按项目边界与职责、最小状态契约、Dify 工作流设计、轮询退出规则、"
                "后端改造清单、风险与边界六部分输出交接与日志驱动轮询方案。"
            ),
        },
        publish=False,
    )

    assert result.run_status == "succeeded"
    assert client.synced_graph is not None

    final_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "llm_final_1")
    packager_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "code_packager_1")
    final_prompt = final_node["data"]["prompt_template"][0]["text"]
    packager_code = packager_node["data"]["code"]

    assert "风险与边界六部分" not in final_prompt
    assert "风险与边界六部分" not in packager_code
    assert "风险与边界" in final_prompt
    assert "风险与边界" in packager_code
