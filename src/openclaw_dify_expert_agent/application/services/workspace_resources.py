from __future__ import annotations

from openclaw_dify_expert_agent.domain.advanced_validation import WorkspaceResourceCatalog
from openclaw_dify_expert_agent.domain.models import ProbeStatus
from openclaw_dify_expert_agent.infrastructure.dify.client import DifyClient


class WorkspaceResourceCatalogService:
    TOOL_KINDS = ("builtin", "api", "workflow", "mcp")

    def __init__(self, dify: DifyClient) -> None:
        self._dify = dify

    def inspect(self) -> WorkspaceResourceCatalog:
        login_probe = self._dify.login()
        if login_probe.status == ProbeStatus.ERROR:
            raise RuntimeError(login_probe.detail)

        catalog = WorkspaceResourceCatalog(probes=[login_probe])
        for kind in self.TOOL_KINDS:
            probe, items = self._dify.list_tools(kind)
            catalog.probes.append(probe)
            catalog.tools_by_kind[kind] = items

        datasource_probe, datasource_plugins = self._dify.list_datasource_plugins()
        catalog.probes.append(datasource_probe)
        catalog.datasource_plugins = datasource_plugins

        dataset_probe, datasets = self._dify.list_datasets()
        catalog.probes.append(dataset_probe)
        catalog.datasets = datasets
        return catalog
