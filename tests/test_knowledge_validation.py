from pathlib import Path

from openclaw_dify_expert_agent.application.services.knowledge_validation import (
    KnowledgeValidationService,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus


class FakeDifyClient:
    def __init__(self) -> None:
        self.synced_graph: dict[str, object] | None = None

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

    def select_default_llm_model(self) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="model", status=ProbeStatus.OK, detail="ok"),
            {"provider": "provider-a", "model": "model-a"},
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
                    "data": {"status": "succeeded", "outputs": {"text": "OCDE"}},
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

    def set_dataset_api_status(self, dataset_id: str, *, enabled: bool) -> ProbeResult:
        return ProbeResult(name="dataset_api_status", status=ProbeStatus.OK, detail="ok")

    def ensure_dataset_api_key(self) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="dataset_api_key", status=ProbeStatus.OK, detail="ok"),
            {"id": "dataset-key-1", "token": "dataset-token-1"},
        )

    def service_api_base_url(self) -> str:
        return "http://localhost/v1"


def test_knowledge_validation_creates_dataset_hit_tests_and_builds_workflow(tmp_path: Path) -> None:
    sample_path = tmp_path / "sample.txt"
    sample_path.write_text("Project codename: OCDE", encoding="utf-8")
    client = FakeDifyClient()

    result = KnowledgeValidationService(client).create_sample_dataset_and_validate(
        sample_path=sample_path,
        validation_query="What is the project codename?",
        app_name="Knowledge Workflow",
    )

    assert result.dataset_id == "dataset-1"
    assert result.indexing_status == "completed"
    assert result.hit_testing["records"][0]["content"] == "Project codename: OCDE"
    assert result.workflow_result is not None
    assert result.workflow_result.run_status == "succeeded"
    assert client.synced_graph is not None
    rewrite_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "rewrite_query_1")
    llm_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "llm_1")
    retrieval_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "knowledge_retrieval_1")
    prompt_text = llm_node["data"]["prompt_template"][0]["text"]
    assert "简体中文" in prompt_text
    assert "根据知识库[文档名称, segment_id: xxx]检索到的信息" in prompt_text
    assert "segment_id" in prompt_text
    assert rewrite_node["data"]["type"] == "llm"
    assert llm_node["data"]["title"] == "知识回答"
    assert retrieval_node["data"]["query_variable_selector"] == ["rewrite_query_1", "text"]
    assert retrieval_node["data"]["title"] == "知识检索"


def test_knowledge_validation_can_build_api_retrieval_workflow(tmp_path: Path) -> None:
    sample_path = tmp_path / "sample.txt"
    sample_path.write_text("Project codename: OCDE", encoding="utf-8")
    client = FakeDifyClient()

    result = KnowledgeValidationService(client).create_sample_dataset_and_validate(
        sample_path=sample_path,
        validation_query="What is the project codename?",
        app_name="Knowledge API Workflow",
        workflow_mode="api-retrieval",
    )

    assert result.workflow_result is not None
    assert result.workflow_result.run_status == "succeeded"
    assert client.synced_graph is not None
    assert any(
        isinstance(node, dict) and node.get("data", {}).get("type") == "http-request"
        for node in client.synced_graph["nodes"]
    )
    rewrite_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "rewrite_query_1")
    llm_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "llm_1")
    http_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "http_1")
    prompt_text = llm_node["data"]["prompt_template"][0]["text"]
    assert "简体中文" in prompt_text
    assert "根据知识库[文档名称, segment_id: xxx]检索到的信息" in prompt_text
    assert rewrite_node["data"]["type"] == "llm"
    assert "{{#rewrite_query_1.text#}}" in http_node["data"]["body"]["data"][0]["value"]
    assert llm_node["data"]["title"] == "知识回答"


def test_knowledge_validation_merges_default_contract_with_custom_suffix(tmp_path: Path) -> None:
    sample_path = tmp_path / "sample.txt"
    sample_path.write_text("Project codename: OCDE", encoding="utf-8")
    client = FakeDifyClient()

    KnowledgeValidationService(client).create_sample_dataset_and_validate(
        sample_path=sample_path,
        validation_query="What is the project codename?",
        app_name="Knowledge Workflow",
        answer_prompt_suffix="额外要求：如果来源字段缺失，要明确写出缺失原因。",
    )

    assert client.synced_graph is not None
    llm_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "llm_1")
    prompt_text = llm_node["data"]["prompt_template"][0]["text"]
    assert "根据知识库[文档名称, segment_id: xxx]检索到的信息" in prompt_text
    assert "额外要求：如果来源字段缺失，要明确写出缺失原因。" in prompt_text
