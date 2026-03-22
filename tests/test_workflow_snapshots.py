from pathlib import Path

from openclaw_dify_expert_agent.application.services.workflow_snapshots import WorkflowBlockSnapshotService
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus


class FakeWorkflowBlocks:
    def list_block_types(self, app_id: str) -> tuple[ProbeResult, list[str]]:
        return (
            ProbeResult(name="blocks", status=ProbeStatus.OK, detail="ok"),
            ["llm", "start"],
        )

    def get_block_config(
        self,
        *,
        app_id: str,
        block_type: str,
        filters: dict[str, object] | None = None,
    ) -> tuple[ProbeResult, dict[str, object]]:
        return (
            ProbeResult(name="block", status=ProbeStatus.OK, detail="ok"),
            {"type": block_type},
        )


class PartiallyFailingWorkflowBlocks(FakeWorkflowBlocks):
    def get_block_config(
        self,
        *,
        app_id: str,
        block_type: str,
        filters: dict[str, object] | None = None,
    ) -> tuple[ProbeResult, dict[str, object] | None]:
        if block_type == "start":
            return (
                ProbeResult(name="block", status=ProbeStatus.ERROR, detail="boom"),
                None,
            )
        return super().get_block_config(app_id=app_id, block_type=block_type, filters=filters)


def test_snapshot_writes_index_and_block_files(tmp_path: Path) -> None:
    service = WorkflowBlockSnapshotService(FakeWorkflowBlocks())

    results = service.snapshot(app_id="app-1", output_dir=tmp_path)

    assert any(item.name == "dify.block_snapshot" for item in results)
    assert (tmp_path / "index.json").exists()
    assert (tmp_path / "failures.json").exists()
    assert (tmp_path / "blocks" / "llm.json").exists()
    assert (tmp_path / "blocks" / "start.json").exists()


def test_snapshot_records_failures_without_aborting(tmp_path: Path) -> None:
    service = WorkflowBlockSnapshotService(PartiallyFailingWorkflowBlocks())

    results = service.snapshot(app_id="app-1", output_dir=tmp_path)

    summary = next(item for item in results if item.name == "dify.block_snapshot")
    assert summary.metadata["success_count"] == 1
    assert summary.metadata["failure_count"] == 1
    assert (tmp_path / "blocks" / "llm.json").exists()
    assert not (tmp_path / "blocks" / "start.json").exists()
    assert '"block_type": "start"' in (tmp_path / "failures.json").read_text(encoding="utf-8")
