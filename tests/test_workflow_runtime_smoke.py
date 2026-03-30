from openclaw_dify_expert_agent.application.services.workflow_runtime_smoke import (
    SMOKE_HTTP_TIMEOUT_MS,
    WorkflowRuntimeSmokeService,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.config.settings import Settings


class FakeDifyClient:
    def __init__(self) -> None:
        self.synced_graph: dict[str, object] | None = None
        self.deleted_app_id: str | None = None

    def login(self) -> ProbeResult:
        return ProbeResult(name="dify.login", status=ProbeStatus.OK, detail="ok")

    def normalize_workflow_runtime_url(self, url: str) -> str:
        return url.replace("127.0.0.1", "host.docker.internal")

    def create_app(self, *, name: str, mode: str, description: str = "") -> tuple[ProbeResult, dict[str, str]]:
        return (
            ProbeResult(name="dify.create_app", status=ProbeStatus.OK, detail="ok"),
            {"id": "app-1", "name": name, "mode": mode},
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
    ) -> tuple[ProbeResult, dict[str, str]]:
        self.synced_graph = graph
        return (ProbeResult(name="dify.sync_draft", status=ProbeStatus.OK, detail="ok"), {"hash": "draft-hash"})

    def run_draft_workflow(
        self,
        *,
        app_id: str,
        inputs: dict[str, object],
        files: list[dict[str, object]] | None = None,
    ) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="dify.run_draft", status=ProbeStatus.OK, detail="ok"),
            [
                {
                    "event": "workflow_finished",
                    "data": {
                        "status": "succeeded",
                        "outputs": {
                            "gateway_status_code": 200,
                            "gateway_body_excerpt": '{"ok": true}',
                            "service_status_code": 401,
                            "service_body_excerpt": '{"code": "unauthorized"}',
                        },
                    },
                }
            ],
        )

    def delete_app(self, app_id: str) -> ProbeResult:
        self.deleted_app_id = app_id
        return ProbeResult(name="dify.delete_app", status=ProbeStatus.OK, detail="deleted")


def test_workflow_runtime_smoke_service_runs_runtime_connectivity_probes() -> None:
    settings = Settings(
        dify_base_url="http://127.0.0.1",
        dify_workflow_service_api_base_url="http://api:5001",
        openclaw_gateway_url="http://127.0.0.1:18789/health",
    )
    client = FakeDifyClient()

    probes = WorkflowRuntimeSmokeService(settings, client).run()

    assert [probe.name for probe in probes] == [
        "dify.workflow_runtime_host",
        "dify.workflow_service_api_runtime",
    ]
    assert all(probe.status == ProbeStatus.OK for probe in probes)
    assert probes[0].metadata["configured_url"] == "http://127.0.0.1:18789/health"
    assert probes[0].metadata["runtime_url"] == "http://host.docker.internal:18789/health"
    assert probes[1].metadata["configured_url"] == "http://api:5001/v1/parameters"
    assert probes[1].metadata["status_code"] == 401
    assert client.deleted_app_id == "app-1"
    assert client.synced_graph is not None
    http_gateway = next(node for node in client.synced_graph["nodes"] if node.get("id") == "http_gateway_1")
    http_service = next(node for node in client.synced_graph["nodes"] if node.get("id") == "http_service_1")
    assert http_gateway["data"]["url"] == "http://host.docker.internal:18789/health"
    assert http_service["data"]["url"] == "http://api:5001/v1/parameters"
    assert http_gateway["data"]["retry_config"] == {"retry_enabled": False, "max_retries": 0, "retry_interval": 0}
    assert http_service["data"]["retry_config"] == {"retry_enabled": False, "max_retries": 0, "retry_interval": 0}
    assert http_gateway["data"]["timeout"] == {
        "max_connect_timeout": SMOKE_HTTP_TIMEOUT_MS,
        "max_read_timeout": SMOKE_HTTP_TIMEOUT_MS,
        "max_write_timeout": SMOKE_HTTP_TIMEOUT_MS,
    }
    assert http_service["data"]["timeout"] == {
        "max_connect_timeout": SMOKE_HTTP_TIMEOUT_MS,
        "max_read_timeout": SMOKE_HTTP_TIMEOUT_MS,
        "max_write_timeout": SMOKE_HTTP_TIMEOUT_MS,
    }


class FakeWarnLoginDifyClient(FakeDifyClient):
    def login(self) -> ProbeResult:
        return ProbeResult(name="dify.login", status=ProbeStatus.WARN, detail="credentials missing")


def test_workflow_runtime_smoke_service_skips_when_login_is_not_ready() -> None:
    settings = Settings(dify_base_url="http://127.0.0.1", dify_workflow_service_api_base_url="http://api:5001")

    probes = WorkflowRuntimeSmokeService(settings, FakeWarnLoginDifyClient()).run()

    assert len(probes) == 1
    assert probes[0].name == "dify.workflow_runtime_smoke"
    assert probes[0].status == ProbeStatus.WARN
