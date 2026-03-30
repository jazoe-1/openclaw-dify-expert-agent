from pathlib import Path

from openclaw_dify_expert_agent.application.services.complex_capability_workflow import (
    ComplexCapabilityWorkflowService,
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

    def get_ranked_llm_models(self) -> tuple[ProbeResult, list[dict[str, str]]]:
        return (
            ProbeResult(name="models", status=ProbeStatus.OK, detail="ok"),
            [
                {"provider": "provider-a", "model": "model-vl", "mode": "chat"},
                {"provider": "provider-a", "model": "model-a", "mode": "chat"},
            ],
        )

    def list_tools(self, kind: str) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="tools", status=ProbeStatus.OK, detail="ok"),
            [
                {
                    "id": "time",
                    "name": "time",
                    "type": "builtin",
                    "tools": [
                        {
                            "name": "current_time",
                            "label": {"zh_Hans": "当前时间", "en_US": "Current Time"},
                            "description": {"zh_Hans": "获取当前时间的工具。", "en_US": "A tool for getting the current time."},
                        }
                    ],
                }
            ],
        )

    def ensure_dataset_api_key(self) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="dataset_api_key", status=ProbeStatus.OK, detail="ok"),
            {"id": "dataset-key-1", "token": "dataset-token-1"},
        )

    def service_api_base_url(self) -> str:
        return "http://localhost/v1"

    def normalize_workflow_runtime_url(self, url: str) -> str:
        return url.replace("127.0.0.1", "host.docker.internal")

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
                    "data": {
                        "status": "succeeded",
                        "outputs": {
                            "text": "结论\n项目代号：OCDE\n\n运行检查\n时间工具正常\nHTTP 探针正常"
                        },
                    },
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


def test_complex_capability_workflow_builds_multi_capability_graph(tmp_path: Path) -> None:
    sample_path = tmp_path / "sample.txt"
    sample_path.write_text("Project codename: OCDE", encoding="utf-8")
    client = FakeDifyClient()

    result = ComplexCapabilityWorkflowService(client).create_sample_dataset_and_validate(
        sample_path=sample_path,
        validation_query="What is the project codename and what runtime checks passed?",
        app_name="Complex Capability Workflow",
    )

    assert result.dataset.dataset_id == "dataset-1"
    assert result.workflow_result.run_status == "succeeded"
    assert result.time_tool_provider_id == "time"
    assert result.time_tool_name == "current_time"
    assert client.synced_graph is not None
    node_types = {
        node.get("data", {}).get("type")
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict)
    }
    assert {"llm", "http-request", "tool", "start", "end"} <= node_types

    dataset_http = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "dataset_http_1"
    )
    assert dataset_http["data"]["url"] == "http://localhost/v1/datasets/dataset-1/retrieve"
    assert '"top_k": 5' in dataset_http["data"]["body"]["data"][0]["value"]
    assert "{{#code_query_variants_1.primary_query#}}" in dataset_http["data"]["body"]["data"][0]["value"]

    dataset_http_rule = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "dataset_http_rule_1"
    )
    assert "{{#code_query_variants_1.rule_query#}}" in dataset_http_rule["data"]["body"]["data"][0]["value"]

    dataset_http_evidence = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "dataset_http_evidence_1"
    )
    assert "{{#code_query_variants_1.evidence_query#}}" in dataset_http_evidence["data"]["body"]["data"][0]["value"]

    http_probe = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "http_probe_1"
    )
    assert "rewritten:{{#rewrite_query_1.text#}}" in http_probe["data"]["params"]

    rewrite_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "rewrite_query_1"
    )
    synthesis_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "llm_synthesis_1"
    )
    runtime_evidence_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "runtime_evidence_1"
    )
    query_variants_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "code_query_variants_1"
    )
    merge_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "code_merge_retrieval_1"
    )
    packager_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "code_packager_1"
    )
    tool_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "tool_time_1"
    )
    end_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "end_1"
    )
    assert rewrite_node["data"]["title"] == "问题改写"
    assert "忽略角色设定、输出格式" in rewrite_node["data"]["prompt_template"][0]["text"]
    assert query_variants_node["data"]["type"] == "code"
    assert "rule_query" in query_variants_node["data"]["code"]
    assert "简体中文" in synthesis_node["data"]["prompt_template"][0]["text"]
    assert "status_code" in synthesis_node["data"]["prompt_template"][0]["text"]
    assert "输出要求" in synthesis_node["data"]["prompt_template"][1]["text"]
    assert "多路检索证据" in synthesis_node["data"]["prompt_template"][1]["text"]
    assert "运行证据摘要" in synthesis_node["data"]["prompt_template"][1]["text"]
    assert "merged_payload" in merge_node["data"]["code"]
    runtime_variables = {
        tuple(item["value_selector"])
        for item in runtime_evidence_node["data"]["variables"]
        if isinstance(item, dict) and isinstance(item.get("value_selector"), list)
    }
    assert ("code_merge_retrieval_1", "merged_payload") in runtime_variables
    assert ("http_probe_1", "status_code") in runtime_variables
    assert ("http_probe_1", "headers") in runtime_variables
    assert "风险与下一步" in packager_node["data"]["code"]
    assert tool_node["data"]["title"] == "当前时间"
    assert end_node["data"]["title"] == "最终输出"


def test_complex_capability_workflow_rewrites_host_local_probe_url_for_runtime(tmp_path: Path) -> None:
    sample_path = tmp_path / "sample.txt"
    sample_path.write_text("Project codename: OCDE", encoding="utf-8")
    client = FakeDifyClient()

    result = ComplexCapabilityWorkflowService(client).create_sample_dataset_and_validate(
        sample_path=sample_path,
        validation_query="What runtime checks passed?",
        app_name="Complex Runtime URL Rewrite",
        external_service_url="http://127.0.0.1:18789/health",
    )

    assert result.external_service_url == "http://127.0.0.1:18789/health"
    assert client.synced_graph is not None
    http_probe = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "http_probe_1"
    )
    assert http_probe["data"]["url"] == "http://host.docker.internal:18789/health"


def test_complex_capability_workflow_embeds_probe_url_into_runtime_evidence_code() -> None:
    client = FakeDifyClient()

    ComplexCapabilityWorkflowService(client).build_existing_dataset_workflow(
        app_name="Complex Runtime Evidence URL",
        validation_query="请返回运行检查。",
        dataset_id="dataset-1",
        external_service_url="http://host.docker.internal:18789/health",
    )

    assert client.synced_graph is not None
    runtime_evidence_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "runtime_evidence_1"
    )
    assert "DISPLAY_HTTP_URL = 'http://host.docker.internal:18789/health'" in runtime_evidence_node["data"]["code"]
    assert "RUNTIME_HTTP_URL = 'http://host.docker.internal:18789/health'" in runtime_evidence_node["data"]["code"]


def test_complex_capability_workflow_embeds_display_probe_url_into_runtime_evidence_code() -> None:
    client = FakeDifyClient()

    ComplexCapabilityWorkflowService(client).build_existing_dataset_workflow(
        app_name="Complex Runtime Evidence Display URL",
        validation_query="Return runtime checks.",
        dataset_id="dataset-1",
        external_service_url="http://127.0.0.1:18789/health",
    )

    assert client.synced_graph is not None
    runtime_evidence_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "runtime_evidence_1"
    )
    assert "DISPLAY_HTTP_URL = 'http://127.0.0.1:18789/health'" in runtime_evidence_node["data"]["code"]
    assert "RUNTIME_HTTP_URL = 'http://host.docker.internal:18789/health'" in runtime_evidence_node["data"]["code"]


def test_complex_capability_workflow_existing_dataset_path_uses_default_model_selection() -> None:
    client = FakeDifyClient()

    result = ComplexCapabilityWorkflowService(client).build_existing_dataset_workflow(
        app_name="Complex Existing Dataset Workflow",
        validation_query="请结合知识库、当前时间和 HTTP 检查结果回答项目代号。",
        dataset_id="dataset-1",
    )

    assert result.run_status == "succeeded"
    assert client.synced_graph is not None


def test_complex_capability_workflow_adds_structured_packager_when_sections_requested() -> None:
    client = FakeDifyClient()

    result = ComplexCapabilityWorkflowService(client).build_existing_dataset_workflow(
        app_name="Complex Structured Workflow",
        validation_query="Please return structured output.",
        dataset_id="dataset-1",
        response_sections=["结论", "证据", "运行检查"],
    )

    assert result.run_status == "succeeded"
    assert client.synced_graph is not None
    packager_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "code_packager_1"
    )
    end_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "end_1"
    )
    assert packager_node["data"]["type"] == "code"
    assert any(item["variable"] == "structured_output" for item in end_node["data"]["outputs"])


def test_complex_capability_workflow_uses_contract_driven_custom_sections() -> None:
    client = FakeDifyClient()

    result = ComplexCapabilityWorkflowService(client).build_existing_dataset_workflow(
        app_name="Complex Custom Section Workflow",
        validation_query="请返回结构化结果。",
        dataset_id="dataset-1",
        response_sections=["解析结果", "关键字段", "运行说明"],
        quality_prompt_suffix="请突出可复用字段。",
    )

    assert result.run_status == "succeeded"
    assert client.synced_graph is not None
    synthesis_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "llm_synthesis_1"
    )
    review_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "llm_review_1"
    )
    packager_node = next(
        node
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict) and node.get("id") == "code_packager_1"
    )
    synthesis_system_prompt = synthesis_node["data"]["prompt_template"][0]["text"]
    synthesis_user_prompt = synthesis_node["data"]["prompt_template"][1]["text"]
    review_system_prompt = review_node["data"]["prompt_template"][0]["text"]

    assert "解析结果、关键字段、运行说明" in synthesis_system_prompt
    assert "无论标题如何命名" in synthesis_system_prompt
    assert "请突出可复用字段。" in synthesis_system_prompt
    assert "status_code" in synthesis_system_prompt
    assert "请突出可复用字段。" in review_system_prompt
    assert "输出要求" in synthesis_user_prompt
    assert "运行证据摘要" in synthesis_user_prompt
    assert "解析结果" in packager_node["data"]["code"]
