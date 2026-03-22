from openclaw_dify_expert_agent.application.services.workflow_blocks import WorkflowBlockCatalogService
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus


class FakeDifyClient:
    def login(self) -> ProbeResult:
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")

    def list_default_workflow_block_configs(
        self,
        app_id: str,
    ) -> tuple[ProbeResult, dict[str, object]]:
        return (
            ProbeResult(name="blocks", status=ProbeStatus.OK, detail="ok"),
            {
                "data": [
                    {"type": "start"},
                    {"type": "llm"},
                    {"block_type": "http-request"},
                ]
            },
        )

    def get_default_workflow_block_config(
        self,
        *,
        app_id: str,
        block_type: str,
        filters: dict[str, object] | None = None,
    ) -> tuple[ProbeResult, dict[str, object]]:
        return (
            ProbeResult(name="block", status=ProbeStatus.OK, detail="ok"),
            {"type": block_type, "filters": filters or {}},
        )


class EmptyWorkflowBlockClient(FakeDifyClient):
    def list_default_workflow_block_configs(
        self,
        app_id: str,
    ) -> tuple[ProbeResult, dict[str, object]]:
        return (
            ProbeResult(name="blocks", status=ProbeStatus.OK, detail="ok"),
            {},
        )


def test_list_block_types_extracts_known_types() -> None:
    service = WorkflowBlockCatalogService(FakeDifyClient())

    probe, block_types = service.list_block_types("app-1")

    assert probe.status == ProbeStatus.OK
    assert block_types == ["http-request", "llm", "start"]


def test_get_block_config_passes_filters_through() -> None:
    service = WorkflowBlockCatalogService(FakeDifyClient())

    probe, payload = service.get_block_config(
        app_id="app-1",
        block_type="tool",
        filters={"provider": "builtin"},
    )

    assert probe.status == ProbeStatus.OK
    assert payload == {"type": "tool", "filters": {"provider": "builtin"}}


def test_list_block_types_falls_back_to_builtin_catalog_when_api_is_empty() -> None:
    service = WorkflowBlockCatalogService(
        EmptyWorkflowBlockClient(),
        fallback_block_types=["llm", "start", "end"],
    )

    probe, block_types = service.list_block_types("app-1")

    assert probe.status == ProbeStatus.WARN
    assert probe.metadata["source"] == "fallback_catalog"
    assert probe.metadata["fallback_reason"] == "empty_api_payload"
    assert block_types == ["end", "llm", "start"]
