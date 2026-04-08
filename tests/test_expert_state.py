from pathlib import Path

from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService
from openclaw_dify_expert_agent.domain.expert import ExplorationMemory, WorkflowArtifactRecord
from openclaw_dify_expert_agent.infrastructure.expert.local_state import LocalExpertStateStore


def test_expert_state_persists_memory_and_workflow_artifacts(tmp_path: Path) -> None:
    service = ExpertStateService(LocalExpertStateStore(tmp_path))

    memory_path = service.save_exploration_memory(
        ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            block_types=["llm", "end"],
        )
    )
    items, artifact_path = service.upsert_workflow_artifact(
        WorkflowArtifactRecord(
            record_id="record-1",
            blueprint_id="minimal-chat-zh",
            scenario="minimal",
            app_id="app-1",
            app_name="Minimal Workflow",
            mode="workflow",
            validation_query="hello",
            published=True,
        )
    )

    assert memory_path.exists()
    assert artifact_path.exists()
    assert len(items) == 1
    assert service.load_exploration_memory() is not None
    assert service.list_workflow_artifacts()[0].record_id == "record-1"


def test_expert_state_can_export_and_import_bundle(tmp_path: Path) -> None:
    source = ExpertStateService(LocalExpertStateStore(tmp_path / "source"))
    source.save_exploration_memory(
        ExplorationMemory(
            generated_at="now",
            dify_base_url="http://localhost",
            block_types=["llm"],
        )
    )
    source.upsert_workflow_artifact(
        WorkflowArtifactRecord(
            record_id="record-1",
            blueprint_id="minimal-chat-zh",
            scenario="minimal",
            app_id="app-1",
            app_name="Minimal Workflow",
            mode="workflow",
            validation_query="hello",
        )
    )
    bundle_path = source.export_bundle(tmp_path / "bundle.json")

    target = ExpertStateService(LocalExpertStateStore(tmp_path / "target"))
    target.import_bundle(bundle_path)

    assert target.load_exploration_memory() is not None
    assert target.list_workflow_artifacts()[0].app_id == "app-1"


def test_expert_state_can_filter_and_remove_workflow_artifacts(tmp_path: Path) -> None:
    service = ExpertStateService(LocalExpertStateStore(tmp_path))
    service.upsert_workflow_artifact(
        WorkflowArtifactRecord(
            record_id="active-1",
            blueprint_id="minimal-chat-zh",
            scenario="minimal",
            app_id="app-1",
            app_name="Active Workflow",
            mode="workflow",
            validation_query="hello",
            lifecycle_status="active",
        )
    )
    service.upsert_workflow_artifact(
        WorkflowArtifactRecord(
            record_id="quarantined-1",
            blueprint_id="knowledge-native-zh",
            scenario="knowledge",
            app_id="app-2",
            app_name="Quarantined Workflow",
            mode="workflow",
            validation_query="hello",
            lifecycle_status="quarantined",
            lifecycle_tags=["migration-drift", "migration:missing_dataset"],
        )
    )

    filtered = service.list_workflow_artifacts(
        lifecycle_statuses=["quarantined"],
        required_tags=["migration-drift"],
    )
    assert [item.record_id for item in filtered] == ["quarantined-1"]

    removed, _ = service.remove_filtered_workflow_artifacts(
        lifecycle_statuses=["quarantined"],
        required_tags=["migration-drift"],
    )
    assert [item.record_id for item in removed] == ["quarantined-1"]
    assert [item.record_id for item in service.list_workflow_artifacts()] == ["active-1"]
