from openclaw_dify_expert_agent.application.services.workspace_resources import (
    WorkspaceResourceCatalogService,
)
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus


class FakeDifyClient:
    def login(self) -> ProbeResult:
        return ProbeResult(name="login", status=ProbeStatus.OK, detail="ok")

    def list_tools(self, kind: str) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="tools", status=ProbeStatus.OK, detail="ok", metadata={"kind": kind}),
            [{"id": f"{kind}-tool"}],
        )

    def list_datasource_plugins(self) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="datasources", status=ProbeStatus.OK, detail="ok"),
            [{"plugin_id": "langgenius/file"}],
        )

    def list_datasets(self) -> tuple[ProbeResult, list[dict[str, object]]]:
        return (
            ProbeResult(name="datasets", status=ProbeStatus.OK, detail="ok"),
            [{"id": "dataset-1"}],
        )


def test_workspace_resource_catalog_collects_tools_datasources_and_datasets() -> None:
    service = WorkspaceResourceCatalogService(FakeDifyClient())

    catalog = service.inspect()

    assert len(catalog.probes) == 7
    assert catalog.tools_by_kind["builtin"] == [{"id": "builtin-tool"}]
    assert catalog.datasource_plugins == [{"plugin_id": "langgenius/file"}]
    assert catalog.datasets == [{"id": "dataset-1"}]
