from openclaw_dify_expert_agent.application.services.long_text_analysis_workflow import (
    DEFAULT_LONG_TEXT_RESPONSE_SECTIONS,
    LongTextAnalysisWorkflowService,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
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
