from pathlib import Path

from openclaw_dify_expert_agent.application.services.advanced_node_validation import (
    AdvancedNodeValidationService,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.dify.advanced_graphs import (
    build_iteration_validation_workflow_graph,
    build_loop_validation_workflow_graph,
    build_native_knowledge_advanced_workflow_graph,
)


class FakeDifyClient:
    def __init__(self) -> None:
        self.synced_graphs: list[dict[str, object]] = []

    def login(self) -> ProbeResult:
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")

    def upload_dataset_file(self, file_path: Path) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="upload", status=ProbeStatus.OK, detail="ok"),
            {"id": "upload-1"},
        )

    def initialize_dataset_from_upload(
        self,
        *,
        upload_file_id: str,
        indexing_technique: str,
        process_rule: dict[str, object],
        retrieval_model: dict[str, object],
        doc_form: str = "text_model",
        doc_language: str = "English",
        embedding_model: str | None = None,
        embedding_model_provider: str | None = None,
    ) -> tuple[ProbeResult, dict[str, object]]:
        return (
            ProbeResult(name="init", status=ProbeStatus.OK, detail="ok"),
            {
                "dataset": {"id": "dataset-1", "name": "sample"},
                "documents": [{"id": "document-1", "name": "sample.txt"}],
            },
        )

    def get_document_indexing_status(
        self,
        *,
        dataset_id: str,
        document_id: str,
    ) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="status", status=ProbeStatus.OK, detail="ok"),
            {"indexing_status": "completed"},
        )

    def hit_test_dataset(
        self,
        *,
        dataset_id: str,
        query: str,
        retrieval_model: dict[str, object],
    ) -> tuple[ProbeResult, dict[str, object]]:
        return (
            ProbeResult(name="hit", status=ProbeStatus.OK, detail="ok"),
            {"records": [{"content": "Project codename: OCDE"}]},
        )

    def create_app(self, *, name: str, mode: str, description: str = "") -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="create", status=ProbeStatus.OK, detail="ok"),
            {"id": f"app-{len(self.synced_graphs) + 1}", "name": name, "mode": mode},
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
        self.synced_graphs.append(graph)
        return (
            ProbeResult(name="sync", status=ProbeStatus.OK, detail="ok"),
            {"hash": "draft-hash-2"},
        )

    def run_draft_workflow(
        self,
        *,
        app_id: str,
        inputs: dict[str, str],
        files: list[dict[str, object]] | None = None,
    ) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="run", status=ProbeStatus.OK, detail="ok"),
            [
                {
                    "event": "workflow_finished",
                    "workflow_run_id": "run-1",
                    "task_id": "task-1",
                    "data": {"status": "succeeded", "outputs": {"ok": True}},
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


def test_iteration_workflow_graph_contains_iteration_shell() -> None:
    graph = build_iteration_validation_workflow_graph()

    node_types = {
        node.get("data", {}).get("type")
        for node in graph["nodes"]
        if isinstance(node, dict)
    }
    assert {"start", "code", "iteration", "iteration-start", "template-transform", "end"} <= node_types

    iteration_node = next(node for node in graph["nodes"] if node.get("id") == "iteration_1")
    template_node = next(node for node in graph["nodes"] if node.get("id") == "template_transform_1")
    assert iteration_node["data"]["start_node_id"] == "iteration_1start"
    assert iteration_node["data"]["output_selector"] == ["template_transform_1", "output"]
    assert iteration_node["data"]["title"] == "迭代"
    assert template_node["data"]["template"] == "迭代项：{{ arg1 }}"


def test_loop_workflow_graph_contains_loop_shell() -> None:
    graph = build_loop_validation_workflow_graph()

    node_types = {
        node.get("data", {}).get("type")
        for node in graph["nodes"]
        if isinstance(node, dict)
    }
    assert {"start", "loop", "loop-start", "assigner", "end"} <= node_types

    loop_node = next(node for node in graph["nodes"] if node.get("id") == "loop_1")
    end_node = next(node for node in graph["nodes"] if node.get("id") == "end_1")
    assert loop_node["data"]["start_node_id"] == "loop_1start"
    assert loop_node["data"]["loop_variables"][0]["label"] == "num"
    assert loop_node["data"]["title"] == "循环"
    assert end_node["data"]["title"] == "最终输出"


def test_native_advanced_graph_contains_knowledge_iteration_and_loop() -> None:
    graph = build_native_knowledge_advanced_workflow_graph(dataset_id="dataset-1")

    node_types = {
        node.get("data", {}).get("type")
        for node in graph["nodes"]
        if isinstance(node, dict)
    }
    assert {"knowledge-retrieval", "iteration", "loop", "code", "assigner", "template-transform", "end"} <= node_types

    synthesis_node = next(node for node in graph["nodes"] if node.get("id") == "code_synthesis_1")
    retrieval_node = next(node for node in graph["nodes"] if node.get("id") == "knowledge_retrieval_1")
    selectors = [item["value_selector"] for item in synthesis_node["data"]["variables"]]
    assert ["knowledge_retrieval_1", "result"] in selectors
    assert ["iteration_1", "output"] in selectors
    assert ["loop_1", "num"] in selectors
    assert retrieval_node["data"]["title"] == "知识检索"
    assert synthesis_node["data"]["title"] == "结果汇总"


def test_advanced_node_suite_builds_three_workflows(tmp_path: Path) -> None:
    sample_path = tmp_path / "sample.txt"
    sample_path.write_text("Project codename: OCDE", encoding="utf-8")
    client = FakeDifyClient()

    result = AdvancedNodeValidationService(client).validate_suite(
        sample_path=sample_path,
        validation_query="What is the project codename?",
        app_name_prefix="Advanced Nodes",
    )

    assert result.dataset is not None
    assert result.dataset.dataset_id == "dataset-1"
    assert result.iteration_workflow.workflow_result.run_status == "succeeded"
    assert result.loop_workflow.workflow_result.run_status == "succeeded"
    assert result.native_knowledge_workflow.workflow_result.run_status == "succeeded"
    assert len(client.synced_graphs) == 3
