import json
from pathlib import Path

from openclaw_dify_expert_agent.application.services.artifact_registry_maintenance import (
    ArtifactRegistryMaintenanceService,
)
from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService
from openclaw_dify_expert_agent.domain.expert import WorkflowArtifactRecord
from openclaw_dify_expert_agent.infrastructure.expert.local_state import LocalExpertStateStore


def test_prune_quarantined_migration_drifts_dry_run_does_not_modify_state(tmp_path: Path) -> None:
    state = ExpertStateService(LocalExpertStateStore(tmp_path / "state"))
    state.upsert_workflow_artifact(
        WorkflowArtifactRecord(
            record_id="quarantined-1",
            blueprint_id="knowledge-native-zh",
            scenario="knowledge",
            app_id="app-1",
            app_name="Quarantined Workflow",
            mode="workflow",
            validation_query="query",
            lifecycle_status="quarantined",
            lifecycle_tags=["migration-drift", "migration:missing_dataset"],
        )
    )
    state.upsert_workflow_artifact(
        WorkflowArtifactRecord(
            record_id="active-1",
            blueprint_id="minimal-chat-zh",
            scenario="minimal",
            app_id="app-2",
            app_name="Healthy Workflow",
            mode="workflow",
            validation_query="query",
            lifecycle_status="active",
        )
    )

    report = ArtifactRegistryMaintenanceService(
        state=state,
        backup_root=tmp_path / "backups",
    ).prune_quarantined_migration_drifts()

    assert report.apply_requested is False
    assert report.matched_count == 1
    assert report.removed_count == 0
    assert report.backup_path is None
    assert [item.record_id for item in state.list_workflow_artifacts()] == ["quarantined-1", "active-1"]


def test_prune_quarantined_migration_drifts_backs_up_and_removes_records(tmp_path: Path) -> None:
    state = ExpertStateService(LocalExpertStateStore(tmp_path / "state"))
    state.upsert_workflow_artifact(
        WorkflowArtifactRecord(
            record_id="quarantined-1",
            blueprint_id="knowledge-native-zh",
            scenario="knowledge",
            app_id="app-1",
            app_name="Quarantined Workflow",
            mode="workflow",
            validation_query="query",
            lifecycle_status="quarantined",
            lifecycle_tags=["migration-drift", "migration:missing_dataset"],
        )
    )
    state.upsert_workflow_artifact(
        WorkflowArtifactRecord(
            record_id="review-1",
            blueprint_id="knowledge-api-zh",
            scenario="knowledge-api",
            app_id="app-2",
            app_name="Review Workflow",
            mode="workflow",
            validation_query="query",
            lifecycle_status="review",
        )
    )

    backup_path = tmp_path / "backups" / "snapshot.json"
    report = ArtifactRegistryMaintenanceService(
        state=state,
        backup_root=tmp_path / "backups",
    ).prune_quarantined_migration_drifts(
        apply=True,
        backup_path=backup_path,
    )

    assert report.apply_requested is True
    assert report.matched_count == 1
    assert report.removed_count == 1
    assert report.backup_path == str(backup_path)
    assert Path(report.backup_path).exists()
    assert [item.record_id for item in state.list_workflow_artifacts()] == ["review-1"]

    payload = json.loads(backup_path.read_text(encoding="utf-8"))
    backup_ids = {
        item["record_id"]
        for item in payload["workflow_artifacts"]
        if isinstance(item, dict) and item.get("record_id")
    }
    assert backup_ids == {"quarantined-1", "review-1"}
