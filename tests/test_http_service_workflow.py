from openclaw_dify_expert_agent.application.services.http_service_workflow import (
    HttpServiceWorkflowService,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus


class FakeDifyClient:
    def __init__(self) -> None:
        self.synced_graph: dict[str, object] | None = None

    def login(self) -> ProbeResult:
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")

    def select_default_llm_model(self) -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="model", status=ProbeStatus.OK, detail="ok"),
            {"provider": "provider-a", "model": "model-a"},
        )

    def get_ranked_llm_models(self) -> tuple[ProbeResult, list[dict[str, str]]]:
        return (
            ProbeResult(name="models", status=ProbeStatus.OK, detail="ok"),
            [{"provider": "provider-a", "model": "model-a", "mode": "chat"}],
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

    def normalize_workflow_runtime_url(self, url: str) -> str:
        return url.replace("127.0.0.1", "host.docker.internal")


def test_http_service_workflow_builds_http_graph() -> None:
    client = FakeDifyClient()
    service = HttpServiceWorkflowService(client)

    result = service.build_and_validate(
        app_name="HTTP Workflow",
        validation_query="ping",
        service_url_template="http://host.docker.internal:18911/solve?query={{#start.query#}}",
    )

    assert result.run_status == "succeeded"
    assert client.synced_graph is not None
    node_types = {
        node.get("data", {}).get("type")
        for node in client.synced_graph["nodes"]
        if isinstance(node, dict)
    }
    assert "http-request" in node_types
    http_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "http_1")
    end_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "end_1")
    assert http_node["data"]["url"] == "http://host.docker.internal:18911/solve?query={{#start.query#}}"
    assert end_node["data"]["type"] == "end"


def test_http_service_workflow_packages_structured_output_when_sections_requested() -> None:
    client = FakeDifyClient()
    service = HttpServiceWorkflowService(client)

    result = service.build_and_validate(
        app_name="HTTP Structured Workflow",
        validation_query="ping",
        service_url_template="http://host.docker.internal:18911/solve?query={{#start.query#}}",
        synthesize_response=True,
        response_sections=["结果", "证据", "运行说明"],
    )

    assert result.run_status == "succeeded"
    assert client.synced_graph is not None
    packager_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "code_packager_1")
    end_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "end_1")
    assert packager_node["data"]["type"] == "code"
    assert any(item["variable"] == "structured_output" for item in end_node["data"]["outputs"])


def test_http_service_workflow_rewrites_host_local_service_url_for_runtime() -> None:
    client = FakeDifyClient()
    service = HttpServiceWorkflowService(client)

    result = service.build_and_validate(
        app_name="HTTP Runtime URL Rewrite",
        validation_query="ping",
        service_url_template="http://127.0.0.1:18911/solve?query={{#start.query#}}",
    )

    assert result.run_status == "succeeded"
    assert client.synced_graph is not None
    http_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "http_1")
    assert http_node["data"]["url"] == "http://host.docker.internal:18911/solve?query={{#start.query#}}"
