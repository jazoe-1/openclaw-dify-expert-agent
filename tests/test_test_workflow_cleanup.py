from pathlib import Path

from openclaw_dify_expert_agent.application.services.expert_state import ExpertStateService
from openclaw_dify_expert_agent.application.services.test_workflow_cleanup import (
    WorkflowCleanupService,
)
from openclaw_dify_expert_agent.domain.expert import WorkflowArtifactRecord
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.expert.local_state import LocalExpertStateStore


class FakeDifyClient:
    def __init__(self) -> None:
        self.deleted_app_ids: list[str] = []

    def login(self) -> ProbeResult:
        return ProbeResult(name="dify.login", status=ProbeStatus.OK, detail="ok")

    def list_all_apps(self, *, limit: int = 100, max_pages: int = 20):
        return (
            ProbeResult(name="dify.apps", status=ProbeStatus.OK, detail="ok"),
            [
                {"id": "app-1", "name": "OCDE E2E 01 Workflow", "mode": "workflow"},
                {"id": "app-2", "name": "Keep Me", "mode": "workflow"},
                {"id": "app-3", "name": "OCDE E2E 02 Workflow", "mode": "workflow"},
            ],
        )

    def delete_app(self, app_id: str) -> ProbeResult:
        self.deleted_app_ids.append(app_id)
        return ProbeResult(name="dify.delete_app", status=ProbeStatus.OK, detail=f"deleted {app_id}")


def test_cleanup_service_deletes_matching_apps_and_prunes_local_artifacts(tmp_path: Path) -> None:
    store = LocalExpertStateStore(tmp_path)
    state = ExpertStateService(store)
    state.upsert_workflow_artifact(
        WorkflowArtifactRecord(
            record_id="record-1",
            blueprint_id="complex-capability-zh",
            scenario="complex",
            app_id="app-1",
            app_name="OCDE E2E 01 Workflow",
            mode="workflow",
            validation_query="query",
        )
    )
    state.upsert_workflow_artifact(
        WorkflowArtifactRecord(
            record_id="record-2",
            blueprint_id="knowledge-native-zh",
            scenario="knowledge",
            app_id="app-2",
            app_name="Keep Me",
            mode="workflow",
            validation_query="query",
        )
    )

    dify = FakeDifyClient()
    report = WorkflowCleanupService(dify=dify, state=state).cleanup_by_prefixes(prefixes=["OCDE E2E"])

    assert report.deleted_count == 2
    assert dify.deleted_app_ids == ["app-1", "app-3"]
    assert {item["app_id"] for item in report.removed_artifacts} == {"app-1"}
    remaining = state.list_workflow_artifacts()
    assert len(remaining) == 1
    assert remaining[0].app_id == "app-2"
