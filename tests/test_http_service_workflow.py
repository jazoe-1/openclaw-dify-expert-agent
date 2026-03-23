from openclaw_dify_expert_agent.application.services.http_service_workflow import (
    HttpServiceWorkflowService,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus


class FakeDifyClient:
    def __init__(self) -> None:
        self.synced_graph: dict[str, object] | None = None

    def login(self) -> ProbeResult:
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")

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
    assert any(
        isinstance(node, dict) and node.get("data", {}).get("type") == "http-request"
        for node in client.synced_graph["nodes"]
    )
    http_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "http_1")
    end_node = next(node for node in client.synced_graph["nodes"] if node.get("id") == "end_1")
    assert http_node["data"]["title"] == "HTTP 服务"
    assert end_node["data"]["title"] == "最终输出"
