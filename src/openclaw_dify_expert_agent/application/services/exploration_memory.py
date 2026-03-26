from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from openclaw_dify_expert_agent.application.services.dify_capability_surface import (
    DifyCapabilitySurfaceService,
)
from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService
from openclaw_dify_expert_agent.application.services.workflow_blocks import WorkflowBlockCatalogService
from openclaw_dify_expert_agent.application.services.workflow_snapshots import WorkflowBlockSnapshotService
from openclaw_dify_expert_agent.application.services.workspace_resources import WorkspaceResourceCatalogService
from openclaw_dify_expert_agent.domain.expert import ExplorationMemory
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.config.settings import Settings
from openclaw_dify_expert_agent.infrastructure.dify.block_catalog import load_block_catalog


class ExplorationMemoryService:
    def __init__(
        self,
        settings: Settings,
        *,
        state: ExpertStateService,
        workspace_resources: WorkspaceResourceCatalogService,
        workflow_blocks: WorkflowBlockCatalogService,
        workflow_snapshots: WorkflowBlockSnapshotService,
    ) -> None:
        self._settings = settings
        self._state = state
        self._workspace_resources = workspace_resources
        self._workflow_blocks = workflow_blocks
        self._workflow_snapshots = workflow_snapshots
        self._capability_surface = DifyCapabilitySurfaceService()

    def load(self) -> ExplorationMemory | None:
        return self._state.load_exploration_memory()

    def refresh(
        self,
        *,
        reference_app_id: str | None = None,
        snapshot_blocks: bool = False,
    ) -> tuple[ExplorationMemory, Path]:
        catalog = self._workspace_resources.inspect()
        probe_summaries = [self._probe_to_mapping(probe) for probe in catalog.probes]

        block_types: list[str]
        block_catalog_source = "fallback_catalog"
        block_snapshot_index_path: str | None = None

        if reference_app_id:
            list_probe, block_types = self._workflow_blocks.list_block_types(reference_app_id)
            probe_summaries.append(self._probe_to_mapping(list_probe))
            block_catalog_source = str(list_probe.metadata.get("source") or "fallback_catalog")

            if snapshot_blocks:
                snapshot_dir = (
                    self._settings.expert_state_dir
                    / "block-snapshots"
                    / reference_app_id
                    / datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
                )
                snapshot_results = self._workflow_snapshots.snapshot(app_id=reference_app_id, output_dir=snapshot_dir)
                probe_summaries.extend(self._probe_to_mapping(probe) for probe in snapshot_results)
                if snapshot_results and snapshot_results[-1].status != ProbeStatus.ERROR:
                    block_snapshot_index_path = str(snapshot_dir / "index.json")
        else:
            block_types = load_block_catalog(
                catalog_path=self._settings.dify_workflow_block_catalog_path,
                extra_block_types=self._settings.extra_workflow_block_types,
            )

        memory = ExplorationMemory(
            generated_at=datetime.now(UTC).isoformat(),
            dify_base_url=self._settings.dify_base_url.rstrip("/"),
            tools_by_kind=catalog.tools_by_kind,
            datasource_plugins=catalog.datasource_plugins,
            datasets=catalog.datasets,
            block_types=block_types,
            block_catalog_source=block_catalog_source,
            block_snapshot_index_path=block_snapshot_index_path,
            probe_summaries=probe_summaries,
            capability_surface=self._capability_surface.build(
                tools_by_kind=catalog.tools_by_kind,
                datasource_plugins=catalog.datasource_plugins,
                datasets=catalog.datasets,
                block_types=block_types,
            ).to_mapping(),
        )
        path = self._state.save_exploration_memory(memory)
        return memory, path

    @staticmethod
    def _probe_to_mapping(probe: ProbeResult) -> dict[str, object]:
        return {
            "name": probe.name,
            "status": probe.status.value,
            "detail": probe.detail,
            "metadata": probe.metadata,
        }
