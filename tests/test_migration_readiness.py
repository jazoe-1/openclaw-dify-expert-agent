import json
import sys
from pathlib import Path

from openclaw_dify_expert_agent.application.services.migration_readiness import (
    MigrationReadinessService,
)
from openclaw_dify_expert_agent.domain.expert import ExplorationMemory, WorkflowArtifactRecord
from openclaw_dify_expert_agent.domain.models import ProbeResult, ProbeStatus
from openclaw_dify_expert_agent.infrastructure.config.settings import Settings


class FakeState:
    def __init__(
        self,
        *,
        memory: ExplorationMemory | None = None,
        artifacts: list[WorkflowArtifactRecord] | None = None,
    ) -> None:
        self._memory = memory
        self._artifacts = list(artifacts or [])

    def load_exploration_memory(self) -> ExplorationMemory | None:
        return self._memory

    def list_workflow_artifacts(self) -> list[WorkflowArtifactRecord]:
        return list(self._artifacts)

    def upsert_workflow_artifact(self, record: WorkflowArtifactRecord):
        for index, item in enumerate(self._artifacts):
            if item.record_id == record.record_id:
                self._artifacts[index] = record
                return list(self._artifacts), Path("artifacts.json")
        self._artifacts.append(record)
        return list(self._artifacts), Path("artifacts.json")


class FakeDify:
    def __init__(
        self,
        *,
        apps: list[dict[str, object]] | None = None,
        datasets: list[dict[str, object]] | None = None,
        tools_by_kind: dict[str, list[dict[str, object]]] | None = None,
    ) -> None:
        self._apps = list(apps or [])
        self._datasets = list(datasets or [])
        self._tools_by_kind = dict(tools_by_kind or {})

    def login(self) -> ProbeResult:
        return ProbeResult(name="dify.login", status=ProbeStatus.OK, detail="ok")

    def list_all_apps(self, *, limit: int = 100, max_pages: int = 20):
        return ProbeResult(name="dify.apps", status=ProbeStatus.OK, detail="ok"), list(self._apps)

    def list_datasets(self):
        return ProbeResult(name="dify.datasets", status=ProbeStatus.OK, detail="ok"), list(self._datasets)

    def list_tools(self, kind: str):
        return ProbeResult(name="dify.tools", status=ProbeStatus.OK, detail="ok"), list(self._tools_by_kind.get(kind, []))

    @staticmethod
    def normalize_workflow_runtime_url(url: str) -> str:
        return url.replace("127.0.0.1", "host.docker.internal").replace("localhost", "host.docker.internal")


class LoginFailingDify(FakeDify):
    def login(self) -> ProbeResult:
        return ProbeResult(name="dify.login", status=ProbeStatus.ERROR, detail="login failed")


def _settings(tmp_path: Path, *, dify_base_url: str) -> Settings:
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    return Settings(
        dify_base_url=dify_base_url,
        openclaw_workspace_path=workspace,
        openclaw_state_dir=tmp_path / "state",
        openclaw_config_path=tmp_path / "openclaw.json",
        openclaw_repo_path=tmp_path / "repo",
    )


def _artifact() -> WorkflowArtifactRecord:
    return WorkflowArtifactRecord(
        record_id="artifact-1",
        blueprint_id="complex-capability-zh",
        scenario="complex",
        app_id="app-1",
        app_name="Complex App",
        mode="workflow",
        validation_query="What is the codename?",
        bound_dataset_ids=["dataset-1"],
        bound_tool_ids=["time::current_time"],
        external_service_urls=["https://api.example.com/health"],
        published=True,
        published_certified=True,
    )


def test_migration_readiness_reports_ready_when_dependencies_exist(tmp_path: Path) -> None:
    settings = _settings(tmp_path, dify_base_url="http://127.0.0.1")
    manifest_path = settings.skill_install_dir / ".ocde-install.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "project_root": str(settings.project_root),
                "python_path": sys.executable,
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding="utf-8",
    )

    service = MigrationReadinessService(
        settings,
        dify=FakeDify(
            apps=[{"id": "app-1", "name": "Complex App"}],
            datasets=[{"id": "dataset-1", "name": "knowledge"}],
            tools_by_kind={
                "builtin": [
                    {
                        "id": "time",
                        "name": "time",
                        "type": "builtin",
                        "tools": [{"name": "current_time", "label": "Current Time"}],
                    }
                ],
                "api": [],
                "workflow": [],
                "mcp": [],
            },
        ),
        state=FakeState(
            memory=ExplorationMemory(generated_at="now", dify_base_url="http://127.0.0.1"),
            artifacts=[_artifact()],
        ),
    )

    report = service.audit()

    assert report.ready is True
    assert report.reuse_routing_ready is True
    assert report.severity_counts["error"] == 0
    assert report.blocking_artifact_count == 0
    assert report.contained_artifact_count == 0
    assert report.issues == []
    assert report.recommended_actions == []
    assert len(report.artifacts) == 1
    assert report.artifacts[0].ready is True
    assert report.artifacts[0].issues == []
    assert report.artifacts[0].remediation_steps == []


def test_migration_readiness_reports_missing_bindings_and_local_url_risks(tmp_path: Path) -> None:
    settings = _settings(tmp_path, dify_base_url="https://dify.new.example.com")
    bundle_path = tmp_path / "bundle.json"
    bundle_path.write_text(
        json.dumps(
            {
                "version": 1,
                "exploration_memory": ExplorationMemory(
                    generated_at="now",
                    dify_base_url="https://dify.old.example.com",
                ).to_mapping(),
                "workflow_artifacts": [
                    WorkflowArtifactRecord(
                        record_id="artifact-2",
                        blueprint_id="complex-capability-zh",
                        scenario="complex",
                        app_id="missing-app",
                        app_name="Complex App",
                        mode="workflow",
                        validation_query="What is the codename?",
                        bound_dataset_ids=["missing-dataset"],
                        bound_tool_ids=["time::current_time"],
                        external_service_urls=["http://127.0.0.1:9000/health"],
                        published=True,
                    ).to_mapping()
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    service = MigrationReadinessService(
        settings,
        dify=FakeDify(
            apps=[],
            datasets=[],
            tools_by_kind={"builtin": [], "api": [], "workflow": [], "mcp": []},
        ),
        state=FakeState(),
    )

    report = service.audit(bundle_path=bundle_path)

    assert report.ready is False
    assert report.reuse_routing_ready is False
    assert {item.code for item in report.issues} >= {
        "install_manifest_missing",
        "dify_base_url_changed",
    }
    assert any("ocde install-skill" in item for item in report.recommended_actions)
    assert any("environment-specific" in item for item in report.recommended_actions)
    assert any("missing Dify datasets" in item for item in report.recommended_actions)
    assert len(report.artifacts) == 1
    codes = {item.code for item in report.artifacts[0].issues}
    assert codes >= {
        "missing_app",
        "missing_dataset",
        "missing_tool",
        "external_service_localhost",
    }
    assert any("target-app-id" in item for item in report.artifacts[0].remediation_steps)
    assert any("missing dataset" in item for item in report.artifacts[0].remediation_steps)
    assert any("required tool provider" in item for item in report.artifacts[0].remediation_steps)
    assert any("127.0.0.1" in item for item in report.artifacts[0].remediation_steps)
    assert any("Do not reuse this artifact" in item for item in report.artifacts[0].remediation_steps)
    assert report.artifacts[0].contained_by_quarantine is False


def test_migration_readiness_can_quarantine_local_dependency_drifts(tmp_path: Path) -> None:
    settings = _settings(tmp_path, dify_base_url="http://127.0.0.1")
    artifact = WorkflowArtifactRecord(
        record_id="artifact-3",
        blueprint_id="knowledge-api-zh",
        scenario="knowledge-api",
        app_id="app-1",
        app_name="Knowledge App",
        mode="workflow",
        validation_query="What is the codename?",
        bound_dataset_ids=["missing-dataset"],
        published=True,
    )
    state = FakeState(
        memory=ExplorationMemory(generated_at="now", dify_base_url="http://127.0.0.1"),
        artifacts=[artifact],
    )
    service = MigrationReadinessService(
        settings,
        dify=FakeDify(
            apps=[{"id": "app-1", "name": "Knowledge App"}],
            datasets=[],
            tools_by_kind={"builtin": [], "api": [], "workflow": [], "mcp": []},
        ),
        state=state,
    )

    report, updated = service.quarantine_local_dependency_drifts()

    assert report.ready is False
    assert len(updated) == 1
    assert updated[0].lifecycle_status == "quarantined"
    assert updated[0].lifecycle_reason.startswith("Artifact failed migration readiness checks")
    assert "migration-drift" in updated[0].lifecycle_tags
    assert "migration:missing_dataset" in updated[0].lifecycle_tags
    assert state.list_workflow_artifacts()[0].lifecycle_status == "quarantined"
    assert any("quarantine-migration-drifts" in item for item in report.recommended_actions)

    contained_report = service.audit()
    assert contained_report.ready is False
    assert contained_report.reuse_routing_ready is True
    assert contained_report.contained_artifact_count == 1
    assert contained_report.blocking_artifact_count == 0
    assert contained_report.artifacts[0].contained_by_quarantine is True
    assert any("already have migration drift contained by quarantine" in item for item in contained_report.recommended_actions)
    assert all("quarantine-migration-drifts" not in item for item in contained_report.recommended_actions)
    assert any("prune-migration-drift-artifacts --apply --json" in item for item in contained_report.recommended_actions)


def test_migration_readiness_login_failure_still_surfaces_local_quarantine_state(tmp_path: Path) -> None:
    settings = _settings(tmp_path, dify_base_url="http://127.0.0.1")
    artifact = WorkflowArtifactRecord(
        record_id="artifact-4",
        blueprint_id="knowledge-native-zh",
        scenario="knowledge-native",
        app_id="app-4",
        app_name="Quarantined Knowledge",
        mode="workflow",
        validation_query="query",
        lifecycle_status="quarantined",
        lifecycle_reason="Artifact failed migration readiness checks and should not be reused until dependencies are rebound: missing_dataset",
        lifecycle_tags=["migration-drift", "migration:missing_dataset"],
    )
    service = MigrationReadinessService(
        settings,
        dify=LoginFailingDify(),
        state=FakeState(
            memory=ExplorationMemory(generated_at="now", dify_base_url="http://127.0.0.1"),
            artifacts=[artifact],
        ),
    )

    report = service.audit()

    assert report.ready is False
    assert report.reuse_routing_ready is False
    assert report.contained_artifact_count == 1
    assert len(report.artifacts) == 1
    assert report.artifacts[0].contained_by_quarantine is True
    assert {item.code for item in report.issues} >= {
        "install_manifest_missing",
        "dify_login_failed",
        "artifact_checks_skipped",
    }
    assert any(item.code == "artifact_not_active" for item in report.artifacts[0].issues)
    assert any("Fix Dify credentials" in item for item in report.recommended_actions)
    assert any("prune-migration-drift-artifacts --apply --json" in item for item in report.recommended_actions)
